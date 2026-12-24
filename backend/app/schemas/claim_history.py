"""发单人私有视图，只输出列表需要的订单与该名额的信息。"""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, field_serializer

from app.schemas.serializers import serialize_datetime_utc


class ClaimHistoryItem(BaseModel):
    order_id: int
    title: str
    price: Decimal
    claimed_at: datetime | None
    status: Literal["CLAIMED", "DELIVERED", "APPROVED", "SETTLED", "CANCELLED", "DISPUTED"]

    @field_serializer("claimed_at")
    def serialize_claimed_at(self, value: datetime | None) -> str | None:
        return serialize_datetime_utc(value)


class ClaimHistoryResponse(BaseModel):
    total: int
    settled: int
    page: int
    page_size: int
    items: list[ClaimHistoryItem]
