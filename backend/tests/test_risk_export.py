"""嫌疑排查证据导出（老板 2026-12-12）回归测试。

覆盖口径：
- 仅管理员可导出；
- 日期区间校验（结束早于开始 / 超过 93 天都 400）；
- 导出的 xlsx 是合法工作簿，含「说明/接单明细/打手画像/IP聚集/钱包流水」五个页签；
- 说明页写清了阈值与「缺失数据不代表没问题」的口径；
- 接单明细按北京时间自然日筛选，且各段耗时列算得出来；
- accept_ip 相同的多个账号会出现在「IP聚集」里；
- 验证码耗时 < 1 秒的单会被标记。
"""

import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy import select

from app.models.order import ClaimLifecycleStatus, Order, OrderClaim, OrderStatus
from app.models.user import User
from tests.conftest import auth_header

EXPORT = "/admin/risk/export"


async def _admin_id(db_session) -> int:
    return (
        await db_session.execute(
            select(User.id).where(User.email == "admin_test@example.com")
        )
    ).scalar_one()


async def _booster_id(db_session, email: str = "booster@example.com") -> int:
    return (
        await db_session.execute(select(User.id).where(User.email == email))
    ).scalar_one()


async def _make_order(db_session, publisher_id: int, created_at: datetime) -> Order:
    order = Order(
        user_id=publisher_id,
        game_name="王者荣耀",
        current_rank="钻石",
        target_rank="王者",
        price=Decimal("100.00"),
        boss_contact="boss-1",
        status=OrderStatus.LOCKED,
        max_claims=1,
        claimed_count=1,
        created_at=created_at,
    )
    db_session.add(order)
    await db_session.commit()
    return order


async def _make_claim(
    db_session,
    *,
    order_id: int,
    booster_id: int,
    claimed_at: datetime,
    delivered_at: datetime | None = None,
    accept_ip: str | None = None,
    captcha_elapsed_ms: int | None = None,
    status: ClaimLifecycleStatus = ClaimLifecycleStatus.CLAIMED,
) -> OrderClaim:
    claim = OrderClaim(
        order_id=order_id,
        booster_id=booster_id,
        status=status,
        created_at=claimed_at,
        delivered_at=delivered_at,
        accept_ip=accept_ip,
        captcha_elapsed_ms=captcha_elapsed_ms,
    )
    db_session.add(claim)
    await db_session.commit()
    return claim


def _load(content: bytes):
    return load_workbook(io.BytesIO(content))


async def test_export_requires_admin(client: AsyncClient, booster_user: dict):
    """普通打手不能导出全站证据。"""
    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-01", "end": "2026-12-02"},
        headers=auth_header(booster_user),
    )
    assert resp.status_code == 403, resp.text


async def test_export_rejects_reversed_range(client: AsyncClient, admin_user: dict):
    """结束日期早于开始日期直接 400，不生成文件。"""
    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-10", "end": "2026-12-01"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 400, resp.text
    assert "结束日期" in resp.json()["detail"]


async def test_export_rejects_too_long_range(client: AsyncClient, admin_user: dict):
    """超过 93 天要求分段导出。"""
    resp = await client.get(
        EXPORT,
        params={"start": "2026-01-01", "end": "2026-12-01"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 400, resp.text
    assert "93" in resp.json()["detail"]


async def test_export_has_all_sheets_and_guide(
    client: AsyncClient, admin_user: dict, booster_user: dict, db_session
):
    """导出的工作簿结构固定：5 个页签，说明页写明阈值与缺失数据口径。"""
    admin_id = await _admin_id(db_session)
    booster_id = await _booster_id(db_session)
    base = datetime(2026, 12, 5, 4, 0, 0)  # UTC，对应北京时间 12:00
    order = await _make_order(db_session, admin_id, base)
    await _make_claim(
        db_session,
        order_id=order.id,
        booster_id=booster_id,
        claimed_at=base + timedelta(seconds=7),
        delivered_at=base + timedelta(seconds=127),
        accept_ip="47.104.110.8",
        captcha_elapsed_ms=420,
    )

    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-05", "end": "2026-12-05"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "risk-evidence-2026-12-05_2026-12-05.xlsx" in resp.headers["content-disposition"]

    wb = _load(resp.content)
    assert wb.sheetnames == ["说明", "接单明细", "打手画像", "IP聚集", "钱包流水"]

    guide = wb["说明"]
    text = "\n".join(
        " ".join(str(c.value) for c in row if c.value is not None)
        for row in guide.iter_rows()
    )
    # 阈值必须写进文件，AI 才能沿用同一口径
    assert "captcha_elapsed_ms" in text
    assert "1000 毫秒" in text or "1000" in text
    # 缺失数据的含义必须写明，避免 AI 把空值当 0
    assert "未采集" in text or "无证据" in text


async def test_export_claim_row_has_gaps_and_evidence(
    client: AsyncClient, admin_user: dict, booster_user: dict, db_session
):
    """接单明细行：每段耗时、接单 IP、验证码耗时、极快过码标记都在。"""
    admin_id = await _admin_id(db_session)
    booster_id = await _booster_id(db_session)
    base = datetime(2026, 12, 6, 4, 0, 0)
    order = await _make_order(db_session, admin_id, base)
    await _make_claim(
        db_session,
        order_id=order.id,
        booster_id=booster_id,
        claimed_at=base + timedelta(seconds=7),      # 发布→接单 7 秒
        delivered_at=base + timedelta(seconds=127),  # 接单→交付 120 秒
        accept_ip="47.104.110.8",
        captcha_elapsed_ms=420,
        status=ClaimLifecycleStatus.DELIVERED,
    )

    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-06", "end": "2026-12-06"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 200, resp.text
    wb = _load(resp.content)
    ws = wb["接单明细"]
    headers = [c.value for c in ws[1]]
    row = [c.value for c in ws[2]]
    data = dict(zip(headers, row))

    assert data["订单号"] == order.id
    assert data["打手ID"] == booster_id
    assert data["发布→接单(秒)"] == 7
    assert data["接单→交付(秒)"] == 120
    assert data["接单IP"] == "47.104.110.8"
    assert data["验证码耗时(毫秒)"] == 420
    assert data["是否极快过码"] == "是"
    assert data["名额状态"] == "已交付待审核"
    # 时间列按北京时间输出（UTC 04:00 → 12:00）
    assert data["接单时间"] == "2026-12-06 12:00:07"


async def test_export_ip_cluster_groups_multiple_accounts(
    client: AsyncClient, admin_user: dict, booster_user: dict, db_session
):
    """同一接单 IP 被两个账号使用 → IP聚集 页出现该 IP 且账号数为 2。"""
    admin_id = await _admin_id(db_session)
    booster_a = await _booster_id(db_session)
    # 造第二个打手账号
    second = User(
        email="booster2@example.com",
        hashed_password="x",
        username="TestBooster2",
        role="BOOSTER",
    )
    db_session.add(second)
    await db_session.commit()
    booster_b = second.id

    base = datetime(2026, 12, 7, 4, 0, 0)
    for bid in (booster_a, booster_b):
        order = await _make_order(db_session, admin_id, base)
        await _make_claim(
            db_session,
            order_id=order.id,
            booster_id=bid,
            claimed_at=base + timedelta(seconds=5),
            accept_ip="47.104.110.8",
        )

    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-07", "end": "2026-12-07"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 200, resp.text
    wb = _load(resp.content)
    ws = wb["IP聚集"]
    headers = [c.value for c in ws[1]]
    rows = [dict(zip(headers, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]
    target = next(r for r in rows if r["接单IP"] == "47.104.110.8")
    assert target["涉及账号数"] == 2
    assert "TestBooster" in target["账号列表"]


async def test_export_excludes_claims_outside_range(
    client: AsyncClient, admin_user: dict, booster_user: dict, db_session
):
    """区间外的接单不出现在明细里（按北京时间自然日边界切）。"""
    admin_id = await _admin_id(db_session)
    booster_id = await _booster_id(db_session)
    # 北京时间 2026-12-08 00:30 → UTC 2026-12-07 16:30（算 12-08 当天）
    inside = datetime(2026, 12, 7, 16, 30, 0)
    # 北京时间 2026-12-07 23:30 → UTC 2026-12-07 15:30（算 12-07，不在 12-08 区间）
    outside = datetime(2026, 12, 7, 15, 30, 0)

    for claimed in (inside, outside):
        order = await _make_order(db_session, admin_id, claimed)
        await _make_claim(
            db_session, order_id=order.id, booster_id=booster_id, claimed_at=claimed
        )

    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-08", "end": "2026-12-08"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 200, resp.text
    wb = _load(resp.content)
    ws = wb["接单明细"]
    # 只有表头 + 1 条数据
    assert ws.max_row == 2, f"期望 1 条明细，实际 {ws.max_row - 1} 条"
    headers = [c.value for c in ws[1]]
    data = dict(zip(headers, [c.value for c in ws[2]]))
    assert data["接单时间"] == "2026-12-08 00:30:00"


async def test_export_legacy_rows_have_blank_evidence(
    client: AsyncClient, admin_user: dict, booster_user: dict, db_session
):
    """功能上线前的老单：IP 与验证码耗时为空，且不会显示成「极快过码」。"""
    admin_id = await _admin_id(db_session)
    booster_id = await _booster_id(db_session)
    base = datetime(2026, 12, 9, 4, 0, 0)
    order = await _make_order(db_session, admin_id, base)
    await _make_claim(
        db_session,
        order_id=order.id,
        booster_id=booster_id,
        claimed_at=base + timedelta(seconds=30),
    )

    resp = await client.get(
        EXPORT,
        params={"start": "2026-12-09", "end": "2026-12-09"},
        headers=auth_header(admin_user),
    )
    assert resp.status_code == 200, resp.text
    ws = _load(resp.content)["接单明细"]
    headers = [c.value for c in ws[1]]
    data = dict(zip(headers, [c.value for c in ws[2]]))
    assert data["接单IP"] in (None, "")
    assert data["验证码耗时(毫秒)"] in (None, "")
    assert data["是否极快过码"] in (None, "")
