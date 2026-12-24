"""当前发单人与一位打手的接单记录。"""

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.order import ClaimLifecycleStatus, Order, OrderClaim, OrderStatus
from app.schemas.claim_history import ClaimHistoryResponse


async def list_claim_history(
    db: AsyncSession, *, publisher_id: int, booster_id: int, page: int, page_size: int
) -> ClaimHistoryResponse:
    # (order_id, booster_id) 唯一。旧的单名额订单只有在整单没有任何名额行时
    # 才回退到主打手，避免把已转派的单或尚未接单的指定对象算成往来。
    any_slot = aliased(OrderClaim)
    legacy = and_(
        Order.booster_id == booster_id,
        Order.status != OrderStatus.PENDING,
        ~exists(select(any_slot.id).where(any_slot.order_id == Order.id)),
    )
    claimed_at = func.coalesce(OrderClaim.created_at, Order.locked_at)
    status = case(
        (OrderClaim.status == ClaimLifecycleStatus.SETTLED, "SETTLED"),
        (OrderClaim.status == ClaimLifecycleStatus.CANCELLED, "CANCELLED"),
        (Order.status == OrderStatus.DISPUTED, "DISPUTED"),
        (OrderClaim.approved_at.is_not(None), "APPROVED"),
        (OrderClaim.status == ClaimLifecycleStatus.DELIVERED, "DELIVERED"),
        (OrderClaim.id.is_not(None), "CLAIMED"),
        (Order.status == OrderStatus.COMPLETED, "SETTLED"),
        (Order.status == OrderStatus.CANCELLED, "CANCELLED"),
        (Order.status == OrderStatus.DELIVERED, "DELIVERED"),
        else_="CLAIMED",
    )
    history = (
        select(
            Order.id.label("order_id"),
            func.coalesce(func.nullif(Order.title, ""), Order.game_name).label("title"),
            Order.price,
            claimed_at.label("claimed_at"),
            status.label("status"),
        )
        .outerjoin(OrderClaim, and_(OrderClaim.order_id == Order.id, OrderClaim.booster_id == booster_id))
        .where(Order.user_id == publisher_id, or_(OrderClaim.id.is_not(None), legacy))
        .subquery()
    )
    total, settled = (
        await db.execute(
            select(func.count(), func.count(case((history.c.status == "SETTLED", 1)))).select_from(history)
        )
    ).one()
    items = (
        (
            await db.execute(
                select(history)
                .order_by(history.c.claimed_at.desc(), history.c.order_id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .mappings()
        .all()
        if total
        else []
    )
    return ClaimHistoryResponse(total=total, settled=settled, page=page, page_size=page_size, items=items)
