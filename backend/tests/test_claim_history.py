"""私有往来记录、名额状态与后台独立开关。"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.models.feature_audit import FeatureAudit
from app.models.order import ClaimLifecycleStatus, Order, OrderClaim, OrderStatus
from tests.conftest import auth_header


async def test_own_claim_history(client, db_session, registered_user, booster_user, admin_user):
    publisher = registered_user["user"]["id"]
    booster = booster_user["user"]["id"]
    other = admin_user["user"]["id"]
    path = f"/users/{booster}/claim-history"

    def order(title, owner=publisher, first=booster, status=OrderStatus.LOCKED, **kw):
        return Order(
            user_id=owner,
            booster_id=first,
            game_name="游戏",
            current_rank="A",
            target_rank="B",
            title=title,
            price=Decimal("20.00"),
            status=status,
            **kw,
        )

    multi = order("多人单", first=other, max_claims=2)
    cancelled = order("已取消名额")
    legacy = order("旧单", status=OrderStatus.COMPLETED, locked_at=datetime(2025, 1, 1))
    assigned = order("未接单", status=OrderStatus.PENDING, first=None, designated_booster_id=booster)
    reassigned = order("只有他人名额")
    unrelated = order("另一发单人", owner=other)
    db_session.add_all([multi, cancelled, legacy, assigned, reassigned, unrelated])
    await db_session.flush()
    db_session.add_all(
        [
            OrderClaim(order_id=multi.id, booster_id=other),
            OrderClaim(order_id=multi.id, booster_id=booster, created_at=datetime(2025, 1, 3)),
            OrderClaim(order_id=reassigned.id, booster_id=other),
            OrderClaim(
                order_id=cancelled.id,
                booster_id=booster,
                created_at=datetime(2025, 1, 2),
                status=ClaimLifecycleStatus.CANCELLED,
            ),
            OrderClaim(order_id=unrelated.id, booster_id=booster),
        ]
    )
    await db_session.commit()

    assert (await client.get(path)).status_code == 401
    headers = auth_header(registered_user)
    assert (await client.get(path, headers=headers, params={"page_size": 51})).status_code == 422
    first = await client.get(path, headers=headers, params={"page_size": 2, "publisher_id": other})
    assert first.status_code == 200, first.text
    data = first.json()
    assert (data["total"], data["settled"]) == (3, 1)
    assert [row["status"] for row in data["items"]] == ["CLAIMED", "CANCELLED"]
    assert data["items"][0] == {
        "order_id": multi.id,
        "title": "多人单",
        "price": "20.00",
        "claimed_at": "2025-01-03T00:00:00Z",
        "status": "CLAIMED",
    }
    second = await client.get(path, headers=headers, params={"page_size": 2, "page": 2})
    assert [row["title"] for row in second.json()["items"]] == ["旧单"]
    assert second.json()["items"][0]["status"] == "SETTLED"
    assert (await client.get(path, headers=auth_header(booster_user))).json()["total"] == 0
    admin_history = (await client.get(path, headers=auth_header(admin_user))).json()
    assert [row["title"] for row in admin_history["items"]] == ["另一发单人"]


async def test_visibility_controls(client, db_session, registered_user, admin_user):
    headers = auth_header(registered_user)
    admin = auth_header(admin_user)
    path = "/admin/site/visibility"
    history = "/users/3/claim-history"
    disabled = {"claim_history_enabled": False, "leaderboard_enabled": False}
    assert (await client.patch(path, headers=headers, json=disabled)).status_code == 403
    assert (await client.get(history, headers=headers)).status_code == 200
    assert (await client.get("/leaderboard", headers=headers)).status_code == 200

    response = await client.patch(path, headers=admin, json=disabled)
    assert response.json() == {**disabled, "after_sale_proof_required": True}
    assert (await client.get(history, headers=headers)).status_code == 403
    for period in ["day", "week", "all"]:
        assert (await client.get(f"/leaderboard?period={period}", headers=headers)).status_code == 403
    response = await client.patch(path, headers=admin, json={"claim_history_enabled": True})
    assert response.json() == {**disabled, "claim_history_enabled": True, "after_sale_proof_required": True}
    assert (await client.get(history, headers=headers)).status_code == 200
    assert (await client.get("/site/settings")).json()["leaderboard_enabled"] is False
    assert (await client.get("/leaderboard", headers=headers)).status_code == 403

    await client.put("/admin/site/settings", json={"site_name": "站点", "leaderboard_enabled": True}, headers=admin)
    assert (await client.get("/leaderboard", headers=headers)).status_code == 200
    changes = (await db_session.scalars(select(FeatureAudit))).all()
    assert len(changes) == 4
    assert all(c.admin_id == admin_user["user"]["id"] and c.previous_value != c.new_value for c in changes)
