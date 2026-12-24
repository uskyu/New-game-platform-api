"""后台「提现机会刷新规则」设置。"""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.models.withdrawal_rule import WithdrawalRefreshMode
from app.schemas.serializers import serialize_datetime_utc


class PaymentPolicy(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_password_enabled: bool
    wechat_payment_change_enabled: bool
    admin_payment_reset_enabled: bool


class PaymentPolicyChange(BaseModel):
    """单次操作只改一个开关，独立于费率和额度设置。"""

    model_config = ConfigDict(extra="forbid", strict=True)

    key: Literal["payment_password_enabled", "wechat_payment_change_enabled", "admin_payment_reset_enabled"]
    enabled: bool


class WithdrawalRuleSettingsResponse(BaseModel):
    """后台提现机会刷新规则。"""

    mode: WithdrawalRefreshMode = Field(
        description="刷新模式：INTERVAL=每隔 N 小时（按用户上次提现起算）；DAILY_NOON=自然日 12:00 刷新",
    )
    interval_hours: int = Field(description="每隔多少小时刷新一次（模式 A 生效）")
    withdrawal_fee_rate: Decimal = Field(
        description="提现手续费率（百分比，如 5.00 表示 5%）"
    )
    updated_at: datetime

    @field_serializer("updated_at")
    def serialize_dt(self, value: datetime | None) -> str | None:
        return serialize_datetime_utc(value)


class WithdrawalRuleSettingsUpdate(BaseModel):
    """保存提现机会刷新规则（修改后立即生效，不烙盘）。"""

    mode: WithdrawalRefreshMode = Field(
        default=WithdrawalRefreshMode.INTERVAL,
        description="刷新模式：INTERVAL / DAILY_NOON",
    )
    interval_hours: int = Field(
        default=24, ge=1, le=168, description="每隔多少小时刷新一次（模式 A 生效）"
    )
    withdrawal_fee_rate: Decimal = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
        description="提现手续费率（百分比，0-100，如 5.00 表示 5%）",
    )

    model_config = ConfigDict(extra="forbid")
