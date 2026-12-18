"""第三方人机验证（壹云 hv）服务端核验。**只用于接单场景**。

接入协议（2026-12-17 实测确认）：
- 前端 ``hv.js`` 调起弹层，访问者通过后回调 ``onSuccess(ticket)``；
- 服务端 ``POST {base}/hv/v1/siteverify``，字段必须用下划线命名：
  ``app_id`` / ``app_secret`` / ``ticket`` / 可选 ``remote_ip``
  （用 camelCase 会返回 HTTP 401 + code 69303「应用编号或应用密钥不正确」）；
- 成功判定：``code == 69300`` **且** ``data.success is True``。
  无效票据返回 200 + ``code 69300`` + ``data.success=False, error='invalid-ticket'``，
  所以**不能只看 HTTP 状态**。

设计约束：
- **密钥只在服务器 .env**：日志里只记录厂商 ``request_id/kind/risk``，绝不打印
  ticket 或 app_secret（连前缀也不打）。
- **票据一次性**：厂商声明票据 2 分钟内只能核验一次；本服务额外在进程内记录
  已消费票据（SHA256），并发双提交时第二笔直接拒绝，不依赖厂商行为。
- **熔断回退**：厂商超时/5xx/鉴权失败时打开熔断，``effective_accept_captcha_mode``
  会在冷却期内把「第三方」降级为「本站图形码」，保证抢单不被厂商故障堵死；
  冷却结束后自动恢复第三方（见 settings.HUMAN_VERIFY_FALLBACK_SECONDS）。
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

MODE_NONE = "NONE"
MODE_SELF_HOSTED = "SELF_HOSTED"
MODE_THIRD_PARTY = "THIRD_PARTY"
VALID_MODES: tuple[str, ...] = (MODE_NONE, MODE_SELF_HOSTED, MODE_THIRD_PARTY)

# 厂商成功业务码
_OK_CODE = 69300
# 进程内已消费票据的保留时长（厂商票据 TTL 120s，留一点余量）
_CONSUMED_TTL_SECONDS = 180.0

# 熔断截止时间（epoch 秒）；0 = 关闭
_circuit_open_until: float = 0.0
# ticket SHA256 -> 过期时间
_consumed: dict[str, float] = {}


@dataclass(frozen=True)
class HumanVerifyResult:
    """一次核验的结果。``unavailable`` 表示「厂商侧不可用/配置缺失/熔断」，"""

    success: bool
    unavailable: bool = False
    code: int | None = None
    message: str = ""
    request_id: str | None = None
    kind: str | None = None
    risk: str | None = None
    hostname: str | None = None
    error: str | None = None


def normalize_mode(value: str | None, *, legacy_enabled: bool = False) -> str:
    """把库里读出的模式归一化；老数据/脏值回退到旧布尔语义。"""
    text = (value or "").strip().upper()
    if text in VALID_MODES:
        return text
    return MODE_SELF_HOSTED if legacy_enabled else MODE_NONE


def circuit_open() -> bool:
    return time.time() < _circuit_open_until


def reset_circuit() -> None:
    """仅供测试/运维复位熔断。"""
    global _circuit_open_until
    _circuit_open_until = 0.0


def _open_circuit(reason: str) -> None:
    global _circuit_open_until
    cooldown = max(5, int(settings.HUMAN_VERIFY_FALLBACK_SECONDS or 60))
    _circuit_open_until = time.time() + cooldown
    logger.warning(
        "human_verify circuit OPEN for %ss: %s", cooldown, reason
    )


def effective_accept_captcha_mode(setting) -> str:
    """接单实际生效的验证方式（含配置缺失与熔断降级）。

    ``THIRD_PARTY`` 只有在密钥已配置且熔断未打开时才真正生效；否则降级为
    ``SELF_HOSTED``（本站图形码始终可用），避免后台选了第三方但服务器没配
    密钥时把接单彻底锁死。
    """
    mode = normalize_mode(
        getattr(setting, "accept_captcha_mode", None),
        legacy_enabled=bool(getattr(setting, "accept_captcha_enabled", False)),
    )
    # 兼容：旧版本只写布尔（mode 仍是默认 NONE）时，以布尔为准。
    # 后台新代码保存三档会同步布尔，不会产生冲突。
    if mode == MODE_NONE and bool(getattr(setting, "accept_captcha_enabled", False)):
        mode = MODE_SELF_HOSTED
    if mode != MODE_THIRD_PARTY:
        return mode
    if not settings.human_verify_configured:
        logger.warning(
            "accept_captcha_mode=THIRD_PARTY but HUMAN_VERIFY_APP_ID/SECRET missing; "
            "falling back to SELF_HOSTED"
        )
        return MODE_SELF_HOSTED
    if circuit_open():
        return MODE_SELF_HOSTED
    return MODE_THIRD_PARTY


def _ticket_key(ticket: str) -> str:
    return hashlib.sha256(ticket.strip().encode("utf-8")).hexdigest()


def _purge_consumed(now: float) -> None:
    stale = [key for key, expire in _consumed.items() if expire <= now]
    for key in stale:
        _consumed.pop(key, None)


def _reject(reason: str, message: str, *, unavailable: bool = False) -> HumanVerifyResult:
    return HumanVerifyResult(
        success=False, unavailable=unavailable, message=message, error=reason
    )


async def verify_human_ticket(
    ticket: str, *, remote_ip: str | None = None
) -> HumanVerifyResult:
    """调厂商 siteverify 核验票据。返回结果；不抛异常。"""
    if not ticket or not ticket.strip():
        return _reject("ticket_missing", "人机验证票据缺失")

    if not settings.human_verify_configured:
        # 配置缺失属于「不可用」，调用方会回退图形码
        return _reject("not_configured", "第三方人机验证未配置", unavailable=True)

    key = _ticket_key(ticket)
    now = time.time()
    _purge_consumed(now)
    if key in _consumed:
        # 同一张票第二次提交：厂商那边大概率也会拒，这里直接拦掉并发双提交
        return _reject("ticket_reused", "人机验证票据已使用")
    # 先记账再请求：网络超时后票据可能已被厂商消费，不允许重放
    _consumed[key] = now + _CONSUMED_TTL_SECONDS

    base = (settings.HUMAN_VERIFY_BASE_URL or "").rstrip("/")
    url = f"{base}/hv/v1/siteverify"
    body: dict[str, str] = {
        "app_id": (settings.HUMAN_VERIFY_APP_ID or "").strip(),
        "app_secret": settings.HUMAN_VERIFY_APP_SECRET.get_secret_value().strip(),
        "ticket": ticket.strip(),
    }
    # remote_ip 是可选项，且厂商会严格比对（不一致返回 ip-mismatch）。
    # 本地调试：浏览器在 127.0.0.1、厂商看到的是公网 IP，必然不匹配；
    # 线上：移动网络在出题与提交之间换 IP 也会误伤正常打手。
    # 票据本身一次性 + 已绑定登录用户与订单，默认不传；确有需要再用 env 打开。
    send_remote_ip = bool(getattr(settings, "HUMAN_VERIFY_SEND_REMOTE_IP", False))
    if remote_ip and send_remote_ip:
        body["remote_ip"] = remote_ip

    started = time.monotonic()
    try:
        async with httpx.AsyncClient(
            timeout=float(settings.HUMAN_VERIFY_TIMEOUT_SECONDS or 6.0)
        ) as client:
            response = await client.post(url, json=body)
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        _open_circuit(f"network {type(exc).__name__}")
        return _reject("vendor_unavailable", "验证服务暂不可用", unavailable=True)

    elapsed_ms = int((time.monotonic() - started) * 1000)

    if response.status_code != 200:
        _open_circuit(f"http {response.status_code}")
        return _reject("vendor_unavailable", "验证服务暂不可用", unavailable=True)

    try:
        payload = response.json()
    except ValueError:
        _open_circuit("invalid json")
        return _reject("vendor_unavailable", "验证服务返回异常", unavailable=True)

    code = payload.get("code")
    data = payload.get("data") or {}
    success = code == _OK_CODE and data.get("success") is True
    result = HumanVerifyResult(
        success=success,
        code=int(code) if isinstance(code, int) else None,
        message=str(payload.get("message") or ""),
        request_id=payload.get("request_id"),
        kind=data.get("kind"),
        risk=data.get("risk"),
        hostname=data.get("hostname"),
        error=None if success else str(data.get("error") or "verify_failed"),
    )

    # 域名绑定校验（可选）：留给生产填写，本地调试留空不校验
    expected_host = (settings.HUMAN_VERIFY_EXPECTED_HOSTNAME or "").strip()
    if success and expected_host and result.hostname and result.hostname != expected_host:
        result = HumanVerifyResult(
            success=False,
            code=result.code,
            message=result.message,
            request_id=result.request_id,
            kind=result.kind,
            risk=result.risk,
            hostname=result.hostname,
            error="hostname_mismatch",
        )

    if result.success:
        logger.info(
            "human_verify accept ok code=%s req=%s kind=%s risk=%s host=%s elapsed=%sms",
            result.code, result.request_id, result.kind, result.risk,
            result.hostname, elapsed_ms,
        )
    else:
        logger.info(
            "human_verify accept failed code=%s error=%s req=%s elapsed=%sms",
            result.code, result.error, result.request_id, elapsed_ms,
        )
    return result
