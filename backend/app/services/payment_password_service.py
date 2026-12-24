"""提现支付密码。所有更新均锁定用户，凭据不写入日志和审计记录。"""

import secrets
from datetime import datetime, timedelta, timezone
from typing import NoReturn

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import ahash_password, averify_password
from app.models.user import User, UserRole
from app.models.withdrawal_rule import WithdrawalRuleSetting
from app.schemas.payment_password import (
    PaymentPasswordResetResponse,
    PaymentPasswordSetup,
    PaymentPasswordStatus,
)
from app.services import user_session_service
from app.services import wechat_auth_service as wechat
from app.services.feature_audit import record_change
from app.services.site_setting_service import get_or_create_site_setting
from app.services.withdrawal_rule_service import get_or_create_withdrawal_rule_setting

RESET_TTL_SECONDS = 15 * 60


def _reject(code: str, message: str, status: int = 400) -> NoReturn:
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def _limit(user_id: int, scope: str) -> None:
    # 即便普通接口关闭限流，短数字密码的验证仍需要保护。
    from app.services import rate_limit_service

    allowed, wait = rate_limit_service.check(f"payment:{scope}:{user_id}", 5, 300)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "payment_rate_limited",
                "message": "尝试次数过多，请稍后再试",
                "retry_after": wait,
            },
            headers={"Retry-After": str(wait)},
        )


async def lock_user(db: AsyncSession, user_id: int) -> User:
    user = await db.scalar(
        select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True)
    )
    if not user:
        _reject("user_not_found", "用户不存在", 404)
    return user


async def _account(db: AsyncSession, current_user: User) -> User:
    version = current_user.token_version
    user = await lock_user(db, current_user.id)
    if not user.is_active or user.token_version != version:
        _reject("account_changed", "账号状态已更新，请重新登录", 403)
    return user


async def _rules(db: AsyncSession) -> WithdrawalRuleSetting:
    # MySQL REPEATABLE READ 下使用锁定读，避免请求开始时的旧快照放行维护期操作。
    rule = await db.scalar(
        select(WithdrawalRuleSetting)
        .where(WithdrawalRuleSetting.id == 1)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    return rule or await get_or_create_withdrawal_rule_setting(db)


def _require_enabled(rule: WithdrawalRuleSetting) -> None:
    if not rule.payment_password_enabled:
        _reject("payment_password_disabled", "提现维护中，请稍后再试", 403)


async def _set_password(user: User, password: str) -> None:
    user.payment_password_hash = await ahash_password(password)
    user.payment_version += 1
    user.payment_reset_hash = None
    user.payment_reset_expires_at = None
    user.payment_change_blocked = False


async def setup(db: AsyncSession, current_user: User, payload: PaymentPasswordSetup) -> None:
    user = await _account(db, current_user)
    _require_enabled(await _rules(db))
    if user.payment_password_state == "set":
        _reject("payment_password_set", "已设置支付密码，请通过微信扫码修改", 409)

    _limit(user.id, "setup")
    if not await averify_password(payload.current_password, user.hashed_password):
        _reject("login_password_invalid", "登录密码错误")

    if user.payment_password_state == "reset_required" and not (
        payload.reset_code
        and user.payment_reset_hash
        and user.payment_reset_expires_at
        and user.payment_reset_expires_at > datetime.now(timezone.utc).replace(tzinfo=None)
        and await averify_password(payload.reset_code, user.payment_reset_hash)
    ):
        _reject("payment_reset_invalid", "重置码无效或已过期，请联系管理员")

    await _set_password(user, payload.payment_password)


async def _verify(user: User, password: str | None) -> None:
    if user.payment_password_state == "reset_required":
        _reject("payment_reset_required", "请使用管理员提供的重置码重新设置支付密码", 409)
    if not user.payment_password_hash:
        _reject("payment_password_unset", "请先设置支付密码", 409)
    _limit(user.id, "verify")
    if not password or not await averify_password(password, user.payment_password_hash):
        _reject("payment_password_invalid", "支付密码错误")


async def verify_withdrawal(db: AsyncSession, current_user: User, payment_password: str) -> None:
    user = await _account(db, current_user)
    _require_enabled(await _rules(db))
    await _verify(user, payment_password)


async def authorize_unbind(db: AsyncSession, current_user: User, payment_password: str | None) -> None:
    """解除原微信须额外验证现有支付密码；待恢复账号须先完成人工核验。"""
    user = await _account(db, current_user)
    if user.payment_password_state != "unset":
        await _verify(user, payment_password)
        user.payment_version += 1


async def admin_reset(db: AsyncSession, user_id: int, admin_id: int, reason: str) -> PaymentPasswordResetResponse:
    user = await lock_user(db, user_id)
    rule = await _rules(db)
    _require_enabled(rule)
    if not rule.admin_payment_reset_enabled:
        _reject("payment_reset_disabled", "管理员重置支付密码已停用", 403)
    if user.role == UserRole.ADMIN or admin_id == user_id:
        _reject("payment_reset_forbidden", "不能重置管理员的支付密码", 403)
    if user.payment_password_state == "unset":
        _reject("payment_password_unset", "用户尚未设置支付密码", 409)

    code = f"{secrets.randbelow(10**12):012d}"
    user.payment_password_hash = None
    user.payment_version += 1
    user.payment_reset_hash = await ahash_password(code)
    user.payment_reset_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        seconds=RESET_TTL_SECONDS
    )
    record_change(db, admin_id=admin_id, key="payment_password_reset", target_user_id=user_id, reason=reason)
    return PaymentPasswordResetResponse(
        message="原支付密码已失效，请将重置码安全交给已核验身份的用户",
        reset_code=code,
        expires_in=RESET_TTL_SECONDS,
    )


async def _change_context(db: AsyncSession, user: User, sid: str) -> tuple[PaymentPasswordStatus, dict | None]:
    """发起、回调和最终提交均按相同条件校验，不信任前端的扫码成功提示。"""
    rule = await _rules(db)
    site = await get_or_create_site_setting(db)
    binding = await wechat.get_binding_by_user(db, user.id)
    status = PaymentPasswordStatus(
        state=user.payment_password_state,
        enabled=rule.payment_password_enabled,
        wechat_change_enabled=rule.wechat_payment_change_enabled,
        wechat_available=site.wechat_auth_enabled and settings.wechat_configured,
        wechat_bound=binding is not None and binding.appid == settings.WECHAT_APP_ID,
        change_verified=False,
        change_blocked=user.payment_change_blocked,
    )
    if not (
        sid
        and status.enabled
        and status.wechat_change_enabled
        and status.wechat_available
        and status.wechat_bound
        and not status.change_blocked
        and status.state == "set"
    ):
        return status, None

    return status, {
        "user_id": user.id,
        "sid": sid,
        "token_version": user.token_version,
        "payment_version": user.payment_version,
        "policy_version": rule.payment_policy_version,
        "binding_id": binding.id,
        "appid": binding.appid,
    }


async def get_status(db: AsyncSession, user: User, sid: str, ticket: str | None) -> PaymentPasswordStatus:
    status, context = await _change_context(db, user, sid)
    status.change_verified = context is not None and wechat.payment_context(ticket) == context
    return status


async def start_change(db: AsyncSession, user: User, sid: str) -> str:
    status, context = await _change_context(db, user, sid)
    if not context:
        if status.change_blocked:
            _reject("payment_change_blocked", "请联系管理员核验身份后重置支付密码", 403)
        if not status.wechat_bound:
            _reject("payment_wechat_unbound", "请先绑定微信")
        _reject("payment_change_disabled", "暂时无法通过微信修改支付密码", 403)
    _limit(user.id, "authorize")
    return wechat.build_state_token(mode="payment", redirect="/wallet", payment=context)


async def confirm_change(db: AsyncSession, state: dict, identity: wechat.WechatIdentity) -> str:
    """回调仅签发短期改密确认，不创建会话、不自动绑定或替换微信。"""
    issued = state["payment"]
    user = await db.get(User, issued["user_id"])
    if not user or not user.is_active:
        _reject("account_disabled", "账号已停用", 403)
    sid = issued["sid"]
    if not await user_session_service.get_valid_session(db, sid, user.id):
        _reject("state_invalid", "当前会话已失效", 403)
    _, context = await _change_context(db, user, sid)
    if not context or context != issued:
        _reject("payment_change_disabled", "扫码确认已失效，请重新发起", 403)
    binding = await wechat.get_binding_by_openid(db, identity.openid)
    if not binding or binding.id != context["binding_id"] or binding.openid != identity.openid:
        _reject("payment_wechat_mismatch", "请使用原绑定微信扫码", 403)
    return wechat.build_payment_ticket(context)


async def change(db: AsyncSession, current_user: User, sid: str, ticket: str | None, password: str) -> None:
    user = await _account(db, current_user)
    _, context = await _change_context(db, user, sid)
    if not context or wechat.payment_context(ticket) != context:
        _reject("payment_confirmation_required", "请重新使用已绑定的微信扫码确认", 403)
    await _set_password(user, password)
