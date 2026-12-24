"""管理员开关变更和支付密码重置审计，随对应业务事务提交。"""

from datetime import datetime

from sqlalchemy import String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FeatureAudit(Base):
    __tablename__ = "feature_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 保留操作者及目标的历史 ID，即使以后账号被删除也不会清空记录。
    admin_id: Mapped[int]
    target_user_id: Mapped[int | None]
    feature: Mapped[str] = mapped_column(String(64))
    previous_value: Mapped[bool | None]
    new_value: Mapped[bool | None]
    reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
