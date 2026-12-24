from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feature_audit import FeatureAudit


def record_change(
    db: AsyncSession,
    *,
    admin_id: int,
    key: str,
    before: bool | None = None,
    after: bool | None = None,
    target_user_id: int | None = None,
    reason: str | None = None,
) -> None:
    """仅接收开关状态和人工核验说明，不保存请求体、支付密码或重置码。"""
    if target_user_id is None and before == after:
        return
    db.add(FeatureAudit(
        admin_id=admin_id, feature=key, previous_value=before, new_value=after,
        target_user_id=target_user_id, reason=reason,
    ))
