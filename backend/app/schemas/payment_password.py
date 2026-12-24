"""提现密码的请求与响应，明文仅存在于提交请求和一次性恢复码响应中。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PaymentPasswordStatus(BaseModel):
    state: Literal["unset", "set", "reset_required"]
    enabled: bool
    wechat_change_enabled: bool
    wechat_available: bool
    wechat_bound: bool
    change_verified: bool
    change_blocked: bool


class PaymentPasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_password: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class PaymentPasswordSetup(PaymentPasswordChange):
    current_password: str = Field(min_length=1, max_length=100, repr=False)
    reset_code: str | None = Field(default=None, pattern=r"^[0-9]{12}$", repr=False)


class PaymentPasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=200)


class PaymentPasswordResetResponse(BaseModel):
    message: str
    reset_code: str = Field(repr=False)
    expires_in: int
