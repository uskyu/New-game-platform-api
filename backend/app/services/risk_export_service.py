"""嫌疑打手证据导出（老板 2026-12-12）。

老板的原话：把这个页面做成可以按年月日选时间段、导出尽可能详细的数据库
内容，「让 AI 直接拿着导出的文件自己分析去」。

因此这个模块的目标不是「给老板看报表」，而是**给 AI 一份不需要再回查数据库
的扁平化证据集**。设计约束：

1. **一个可疑打手一行**是错的——分析「同 IP 多号」「秒接过码」需要的是
   **接单事件级**明细。所以主表是「每条名额一行」，把该打手当时的画像快照
   一起带上，AI 自己聚合。
2. **口径必须写进文件**：每个字段的中文名、单位、时间基准（UTC）、判定阈值
   都要作为表头和「说明」页一起导出。AI 拿到就知道 ``captcha_elapsed_ms``
   是毫秒、``gap_*`` 是秒。
3. **不伪造数据**：历史数据没有采集的列（IP/验证码耗时）输出空值并在说明页
   写清「功能上线前的单没有采集」，而不是填 0 —— 否则 AI 会把「0 毫秒过码」
   当成机器证据，误伤真人打手。
4. **只读**：全部是 SELECT，不写任何表。

输出格式用 xlsx（openpyxl 已在依赖里，pandas 不必引入）：多 sheet 结构
让 AI 能分别读「说明」「接单明细」「用户画像」「IP 聚集」「钱包流水」。
"""

from __future__ import annotations

import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import ClaimLifecycleStatus, Order, OrderClaim, OrderStatus
from app.models.order_after_sale import OrderAfterSale
from app.models.order_cancel_request import OrderCancelRequest
from app.models.user import User, UserRole
from app.models.wallet import Wallet, WalletTransaction, WalletTransactionType

# 证据链里算「可疑」的默认阈值。导出文件会把这些值写进说明页，
# 让 AI 用同一套口径，而不是自己发明标准。
FAST_CAPTCHA_MS = 1000  # 验证码签发 → 提交 < 1 秒：人手基本做不到
FAST_ACCEPT_SECONDS = 10  # 发布 → 接单 < 10 秒
FAST_DELIVER_SECONDS = 300  # 接单 → 交付 < 5 分钟：疑似假交付

PENALTY_TYPES = (
    WalletTransactionType.COMPENSATION_DEDUCT,
    WalletTransactionType.CANCEL_COMPENSATION_DEDUCT,
    WalletTransactionType.AFTERSALE_DEDUCTION,
    WalletTransactionType.AFTERSALE_DEPOSIT_DEDUCTION,
)

CLAIM_STATUS_LABELS = {
    "CLAIMED": "进行中",
    "DELIVERED": "已交付待审核",
    "SETTLED": "已结算",
    "CANCELLED": "已撤销",
}
ORDER_STATUS_LABELS = {
    "PENDING": "待接单",
    "LOCKED": "进行中",
    "DELIVERED": "待确认",
    "COMPLETED": "已完成",
    "DISPUTED": "争议中",
    "CANCELLED": "已取消",
}

_HEADER_FILL = PatternFill("solid", fgColor="1F2937")
_HEADER_FONT = Font(color="FFFFFF", bold=True)


def _cn(day: date) -> datetime:
    """把「北京时间某天 00:00」转成库里存的 naive UTC。"""
    local_start = datetime.combine(day, time.min, tzinfo=timezone(timedelta(hours=8)))
    return local_start.astimezone(timezone.utc).replace(tzinfo=None)


def _cn_end(day: date) -> datetime:
    """北京时间某天 23:59:59.999999 → naive UTC（左闭右开右端）。"""
    local_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=timezone(timedelta(hours=8)))
    return local_end.astimezone(timezone.utc).replace(tzinfo=None)


def _dt(value: datetime | None) -> str:
    """UTC naive → 北京时间字符串，导出给人/AI 读。"""
    if value is None:
        return ""
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    return aware.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def _seconds(later: datetime | None, earlier: datetime | None) -> int | None:
    if later is None or earlier is None:
        return None
    delta = int((later - earlier).total_seconds())
    return delta if delta >= 0 else None


def _money(value: Decimal | None) -> float:
    return float(value) if value is not None else 0.0


class RiskExportService:
    """按时间段导出嫌疑排查证据集（只读）。"""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def build_workbook(
        self,
        *,
        start: date,
        end: date,
        only_boosters: bool = True,
        min_cancel_rate: float = 0.0,
    ) -> tuple[bytes, dict[str, Any]]:
        """生成 xlsx 字节流 + 摘要（供前端展示「导出了多少行」）。

        时间窗按**北京时间自然日**解释，左闭右开。
        """
        since = _cn(start)
        until = _cn_end(end)

        claim_rows = await self._load_claims(since, until)
        booster_ids = sorted({row["booster_id"] for row in claim_rows})

        profiles = await self._load_profiles(booster_ids, since, until)
        wallet_rows = await self._load_wallet_tx(booster_ids, since, until)
        ip_index = self._build_ip_index(claim_rows)

        # 只在「接单明细」有时过滤可疑打手：没命中任何规则的整行丢掉，
        # 但默认不过滤（导出是要给 AI 全量找规律，不是只给结论）。
        if only_boosters and min_cancel_rate > 0:
            claim_rows = [
                row
                for row in claim_rows
                if profiles.get(row["booster_id"], {}).get("cancel_rate", 0) >= min_cancel_rate
            ]

        wb = Workbook()
        self._sheet_guide(wb, start, end, len(claim_rows), len(profiles))
        self._sheet_claims(wb, claim_rows, ip_index)
        self._sheet_profiles(wb, profiles)
        self._sheet_ip_clusters(wb, claim_rows, profiles)
        self._sheet_wallet(wb, wallet_rows)

        buf = io.BytesIO()
        wb.save(buf)
        summary = {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "claims": len(claim_rows),
            "boosters": len(profiles),
            "ip_clusters": len({row["accept_ip"] for row in claim_rows if row["accept_ip"]}),
            "wallet_tx": len(wallet_rows),
            "fast_captcha": sum(
                1
                for row in claim_rows
                if row["captcha_elapsed_ms"] is not None
                and row["captcha_elapsed_ms"] < FAST_CAPTCHA_MS
            ),
        }
        return buf.getvalue(), summary

    # ------------------------------------------------------------------
    # 数据加载
    # ------------------------------------------------------------------
    async def _load_claims(self, since: datetime, until: datetime) -> list[dict[str, Any]]:
        """接单事件明细：窗口内所有名额 + 订单 + 打手基本信息。"""
        stmt = (
            select(
                OrderClaim.id.label("claim_id"),
                OrderClaim.order_id,
                OrderClaim.booster_id,
                OrderClaim.status,
                OrderClaim.created_at.label("claimed_at"),
                OrderClaim.delivered_at,
                OrderClaim.approved_at,
                OrderClaim.settled_at,
                OrderClaim.delivery_rejected_at,
                OrderClaim.delivery_rejection_reason,
                OrderClaim.approved_deduction,
                OrderClaim.accept_ip,
                OrderClaim.captcha_elapsed_ms,
                Order.id.label("oid"),
                Order.title,
                Order.game_name,
                Order.price,
                Order.status.label("order_status"),
                Order.created_at.label("published_at"),
                Order.user_id.label("publisher_id"),
                Order.max_claims,
                User.username,
                User.email,
                User.credit_score,
                User.can_accept,
                User.is_active,
            )
            .join(Order, Order.id == OrderClaim.order_id)
            .join(User, User.id == OrderClaim.booster_id)
            .where(
                OrderClaim.created_at >= since,
                OrderClaim.created_at < until,
            )
            .order_by(OrderClaim.created_at.asc())
        )
        rows = (await self._db.execute(stmt)).all()

        out: list[dict[str, Any]] = []
        for r in rows:
            claim_status = r.status.value if hasattr(r.status, "value") else str(r.status)
            order_status = (
                r.order_status.value if hasattr(r.order_status, "value") else str(r.order_status)
            )
            if order_status == OrderStatus.CANCELLED.value and claim_status in (
                ClaimLifecycleStatus.CLAIMED.value,
                ClaimLifecycleStatus.DELIVERED.value,
            ):
                claim_status = ClaimLifecycleStatus.CANCELLED.value
            accept_gap = _seconds(r.claimed_at, r.published_at)
            deliver_gap = _seconds(r.delivered_at, r.claimed_at)
            out.append(
                {
                    "claim_id": int(r.claim_id),
                    "order_id": int(r.order_id),
                    "booster_id": int(r.booster_id),
                    "booster_name": r.username,
                    "booster_email": r.email,
                    "claim_status": claim_status,
                    "order_status": order_status,
                    "game_name": r.game_name,
                    "title": r.title,
                    "price": _money(r.price),
                    "published_at": r.published_at,
                    "claimed_at": r.claimed_at,
                    "delivered_at": r.delivered_at,
                    "approved_at": r.approved_at,
                    "settled_at": r.settled_at,
                    "accept_gap_seconds": accept_gap,
                    "deliver_gap_seconds": deliver_gap,
                    "approve_gap_seconds": _seconds(r.approved_at, r.delivered_at),
                    "settle_gap_seconds": _seconds(r.settled_at, r.approved_at),
                    "accept_ip": r.accept_ip,
                    "captcha_elapsed_ms": r.captcha_elapsed_ms,
                    "delivery_rejected_at": r.delivery_rejected_at,
                    "delivery_rejection_reason": r.delivery_rejection_reason,
                    "approved_deduction": _money(r.approved_deduction),
                    "publisher_id": int(r.publisher_id),
                }
            )
        return out

    async def _load_profiles(
        self, booster_ids: list[int], since: datetime, until: datetime
    ) -> dict[int, dict[str, Any]]:
        """窗口内每个打手的画像：撤销率、扣款、售后、极快交付次数。"""
        if not booster_ids:
            return {}

        profiles: dict[int, dict[str, Any]] = {}

        from sqlalchemy import case as sa_case

        # 名额层统计：一次分组拿总数/撤销/结算/首末接单时间
        stats = (
            await self._db.execute(
                select(
                    OrderClaim.booster_id,
                    func.count(OrderClaim.id).label("total"),
                    func.sum(
                        sa_case((OrderClaim.status == ClaimLifecycleStatus.CANCELLED.value, 1), else_=0)
                    ).label("cancelled"),
                    func.sum(
                        sa_case((OrderClaim.status == ClaimLifecycleStatus.SETTLED.value, 1), else_=0)
                    ).label("settled"),
                    func.min(OrderClaim.created_at).label("first_claim"),
                    func.max(OrderClaim.created_at).label("last_claim"),
                )
                .where(
                    OrderClaim.booster_id.in_(booster_ids),
                    OrderClaim.created_at >= since,
                    OrderClaim.created_at < until,
                )
                .group_by(OrderClaim.booster_id)
            )
        ).all()

        for row in stats:
            total = int(row.total or 0)
            cancelled = int(row.cancelled or 0)
            profiles[int(row.booster_id)] = {
                "booster_id": int(row.booster_id),
                "total_claims": total,
                "cancelled_claims": cancelled,
                "settled_claims": int(row.settled or 0),
                "cancel_rate": round(cancelled / total, 4) if total else 0.0,
                "first_claim_at": row.first_claim,
                "last_claim_at": row.last_claim,
            }

        # 用户基础信息
        users = (
            await self._db.execute(
                select(
                    User.id,
                    User.username,
                    User.email,
                    User.credit_score,
                    User.can_accept,
                    User.is_active,
                    User.created_at,
                    func.coalesce(Wallet.deposit_balance, 0).label("deposit"),
                    func.coalesce(Wallet.available_balance, 0).label("available"),
                )
                .outerjoin(Wallet, Wallet.user_id == User.id)
                .where(User.id.in_(booster_ids))
            )
        ).all()
        for u in users:
            entry = profiles.setdefault(int(u.id), {"booster_id": int(u.id)})
            entry.update(
                {
                    "username": u.username,
                    "email": u.email,
                    "credit_score": u.credit_score,
                    "can_accept": bool(u.can_accept),
                    "is_active": bool(u.is_active),
                    "registered_at": u.created_at,
                    "deposit_balance": _money(u.deposit),
                    "available_balance": _money(u.available),
                }
            )

        # 扣款统计
        penalties = (
            await self._db.execute(
                select(
                    WalletTransaction.booster_id,
                    func.count(WalletTransaction.id).label("cnt"),
                    func.sum(func.abs(WalletTransaction.amount)).label("amount"),
                )
                .where(
                    WalletTransaction.booster_id.in_(booster_ids),
                    WalletTransaction.created_at >= since,
                    WalletTransaction.created_at < until,
                    WalletTransaction.type.in_(PENALTY_TYPES),
                )
                .group_by(WalletTransaction.booster_id)
            )
        ).all()
        for p in penalties:
            entry = profiles.setdefault(int(p.booster_id), {"booster_id": int(p.booster_id)})
            entry["penalty_count"] = int(p.cnt or 0)
            entry["penalty_amount"] = _money(p.amount)

        # 售后发起次数
        after_sales = (
            await self._db.execute(
                select(OrderAfterSale.booster_id, func.count(OrderAfterSale.id))
                .where(
                    OrderAfterSale.booster_id.in_(booster_ids),
                    OrderAfterSale.created_at >= since,
                    OrderAfterSale.created_at < until,
                )
                .group_by(OrderAfterSale.booster_id)
            )
        ).all()
        for bid, cnt in after_sales:
            entry = profiles.setdefault(int(bid), {"booster_id": int(bid)})
            entry["after_sale_count"] = int(cnt or 0)

        # 取消协商发起次数
        cancels = (
            await self._db.execute(
                select(OrderCancelRequest.requester_id, func.count(OrderCancelRequest.id))
                .where(
                    OrderCancelRequest.requester_id.in_(booster_ids),
                    OrderCancelRequest.created_at >= since,
                    OrderCancelRequest.created_at < until,
                )
                .group_by(OrderCancelRequest.requester_id)
            )
        ).all()
        for bid, cnt in cancels:
            entry = profiles.setdefault(int(bid), {"booster_id": int(bid)})
            entry["cancel_request_count"] = int(cnt or 0)

        return profiles

    async def _load_wallet_tx(
        self, booster_ids: list[int], since: datetime, until: datetime
    ) -> list[dict[str, Any]]:
        """窗口内这些打手的全部钱包流水（含扣款、充值、提现、保证金划转）。"""
        if not booster_ids:
            return []
        rows = (
            await self._db.execute(
                select(
                    WalletTransaction.booster_id,
                    WalletTransaction.type,
                    WalletTransaction.amount,
                    WalletTransaction.balance_before,
                    WalletTransaction.balance_after,
                    WalletTransaction.order_id,
                    WalletTransaction.remark,
                    WalletTransaction.created_at,
                )
                .where(
                    WalletTransaction.booster_id.in_(booster_ids),
                    WalletTransaction.created_at >= since,
                    WalletTransaction.created_at < until,
                )
                .order_by(WalletTransaction.created_at.asc())
                .limit(50000)
            )
        ).all()
        return [
            {
                "booster_id": int(r.booster_id),
                "type": r.type.value if hasattr(r.type, "value") else str(r.type),
                "amount": _money(r.amount),
                "balance_before": _money(r.balance_before),
                "balance_after": _money(r.balance_after),
                "order_id": int(r.order_id) if r.order_id else None,
                "remark": r.remark,
                "created_at": r.created_at,
            }
            for r in rows
        ]

    def _build_ip_index(self, claim_rows: list[dict[str, Any]]) -> dict[str, list[int]]:
        """IP → 使用过它的打手 ID 列表（同一 IP 多号 = 强嫌疑）。"""
        index: dict[str, set[int]] = defaultdict(set)
        for row in claim_rows:
            ip = row.get("accept_ip")
            if ip:
                index[ip].add(row["booster_id"])
        return {ip: sorted(ids) for ip, ids in index.items()}

    # ------------------------------------------------------------------
    # Sheet 渲染
    # ------------------------------------------------------------------
    @staticmethod
    def _write_header(ws, headers: list[str]) -> None:
        ws.append(headers)
        for idx, _ in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=idx)
            cell.fill = _HEADER_FILL
            cell.font = _HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.freeze_panes = "A2"

    @staticmethod
    def _autosize(ws, widths: list[int]) -> None:
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width

    def _sheet_guide(
        self, wb: Workbook, start: date, end: date, claim_count: int, booster_count: int
    ) -> None:
        """说明页：口径、阈值、字段含义。AI 读第一页就知道怎么算。"""
        ws = wb.active
        ws.title = "说明"
        ws["A1"] = "嫌疑打手证据导出"
        ws["A1"].font = Font(size=14, bold=True)
        rows = [
            ("导出时间范围（北京时间）", f"{start.isoformat()} 00:00:00 至 {end.isoformat()} 23:59:59"),
            ("统计口径", "接单事件级：一行 = 一个订单名额（order_claims）"),
            ("时间基准", "所有 *_at 列已转换为北京时间（UTC+8）；数据库中存的是 UTC"),
            ("明细行数", claim_count),
            ("涉及打手数", booster_count),
            ("", ""),
            ("【判定阈值（本文件统一口径，请沿用）】", ""),
            ("极快过码", f"captcha_elapsed_ms < {FAST_CAPTCHA_MS} 毫秒（人手看图输入几乎不可能低于 1 秒）"),
            ("秒接单", f"accept_gap_seconds < {FAST_ACCEPT_SECONDS} 秒（发布到接单）"),
            ("极快交付", f"deliver_gap_seconds < {FAST_DELIVER_SECONDS} 秒（接单到交付，疑似假截图）"),
            ("同 IP 多号", "同一 accept_ip 被多个不同 booster_id 使用"),
            ("", ""),
            ("【重要：缺失数据的含义】", ""),
            ("accept_ip 为空", "该单产生于 2026-12-12 功能上线前，未采集接单 IP。这不代表没有问题，只是无证据。"),
            ("captcha_elapsed_ms 为空", "同上，或该单接单时后台未开启验证码。切勿当成 0 毫秒处理。"),
            ("", ""),
            ("【各 Sheet 说明】", ""),
            ("接单明细", "每条名额一行：发布→接单→交付→审核→结算 全流程耗时、接单 IP、验证码耗时、交付驳回原因"),
            ("打手画像", "窗口内每个打手的聚合：撤销率、扣款次数金额、售后次数、取消协商次数、当前余额与保证金"),
            ("IP聚集", "同一接单 IP 被几个不同账号使用，用于识别机房/脚本/一人多号"),
            ("钱包流水", "窗口内全部资金变动，可用于核对「被扣款」与「提现被拒」等事实"),
            ("", ""),
            ("【使用建议】", ""),
            ("1", "先看「IP聚集」sheet：同一 IP 账号数 >= 2 优先人工复核"),
            ("2", "再看「接单明细」按 captcha_elapsed_ms 升序：< 1000ms 且多次出现 = 脚本过码"),
            ("3", "结合「打手画像」撤销率 >= 25% 且样本 >= 4"),
            ("4", "以上任两项同时命中，基本可判定为自动化/外挂，建议处置"),
        ]
        for key, value in rows:
            ws.append([key, value])
        ws.column_dimensions["A"].width = 34
        ws.column_dimensions["B"].width = 110
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    def _sheet_claims(
        self, wb: Workbook, claim_rows: list[dict[str, Any]], ip_index: dict[str, list[int]]
    ) -> None:
        ws = wb.create_sheet("接单明细")
        headers = [
            "接单记录ID", "订单号", "打手ID", "打手账号", "打手邮箱",
            "名额状态", "订单状态", "游戏", "订单标题", "金额",
            "发单人ID",
            "发布时间", "接单时间", "交付时间", "审核通过时间", "结算时间",
            "发布→接单(秒)", "接单→交付(秒)", "交付→审核(秒)", "审核→结算(秒)",
            "接单IP", "同IP账号数", "验证码耗时(毫秒)", "是否极快过码",
            "交付驳回时间", "交付驳回原因", "审核扣赔偿",
        ]
        self._write_header(ws, headers)
        for r in claim_rows:
            ip = r.get("accept_ip")
            peers = len(ip_index.get(ip, [])) if ip else ""
            elapsed = r.get("captcha_elapsed_ms")
            ws.append(
                [
                    r["claim_id"],
                    r["order_id"],
                    r["booster_id"],
                    r["booster_name"],
                    r["booster_email"],
                    CLAIM_STATUS_LABELS.get(r["claim_status"], r["claim_status"]),
                    ORDER_STATUS_LABELS.get(r["order_status"], r["order_status"]),
                    r["game_name"],
                    r["title"],
                    r["price"],
                    r["publisher_id"],
                    _dt(r["published_at"]),
                    _dt(r["claimed_at"]),
                    _dt(r["delivered_at"]),
                    _dt(r["approved_at"]),
                    _dt(r["settled_at"]),
                    r["accept_gap_seconds"],
                    r["deliver_gap_seconds"],
                    r["approve_gap_seconds"],
                    r["settle_gap_seconds"],
                    ip or "",
                    peers,
                    elapsed if elapsed is not None else "",
                    "是" if elapsed is not None and elapsed < FAST_CAPTCHA_MS else "",
                    _dt(r["delivery_rejected_at"]),
                    r["delivery_rejection_reason"] or "",
                    r["approved_deduction"] or "",
                ]
            )
        self._autosize(
            ws,
            [12, 10, 9, 14, 22, 14, 10, 12, 26, 9, 10,
             20, 20, 20, 20, 20, 14, 14, 14, 14, 16, 11, 16, 12, 20, 30, 12],
        )

    def _sheet_profiles(self, wb: Workbook, profiles: dict[int, dict[str, Any]]) -> None:
        ws = wb.create_sheet("打手画像")
        headers = [
            "打手ID", "账号", "邮箱", "注册时间", "信用分", "可接单", "账号启用",
            "窗口内接单数", "已撤销数", "已结算数", "撤销率",
            "扣款次数", "扣款金额", "售后次数", "取消协商次数",
            "当前可用余额", "当前保证金",
            "首次接单", "最后接单",
        ]
        self._write_header(ws, headers)
        for bid in sorted(profiles):
            p = profiles[bid]
            ws.append(
                [
                    bid,
                    p.get("username", ""),
                    p.get("email", ""),
                    _dt(p.get("registered_at")),
                    p.get("credit_score", ""),
                    "是" if p.get("can_accept") else "否",
                    "是" if p.get("is_active") else "否",
                    p.get("total_claims", 0),
                    p.get("cancelled_claims", 0),
                    p.get("settled_claims", 0),
                    p.get("cancel_rate", 0.0),
                    p.get("penalty_count", 0),
                    p.get("penalty_amount", 0.0),
                    p.get("after_sale_count", 0),
                    p.get("cancel_request_count", 0),
                    p.get("available_balance", 0.0),
                    p.get("deposit_balance", 0.0),
                    _dt(p.get("first_claim_at")),
                    _dt(p.get("last_claim_at")),
                ]
            )
        self._autosize(
            ws,
            [9, 16, 24, 20, 8, 8, 8, 12, 10, 10, 9, 10, 11, 9, 12, 13, 12, 20, 20],
        )

    def _sheet_ip_clusters(
        self,
        wb: Workbook,
        claim_rows: list[dict[str, Any]],
        profiles: dict[int, dict[str, Any]],
    ) -> None:
        ws = wb.create_sheet("IP聚集")
        self._write_header(
            ws, ["接单IP", "涉及账号数", "账号列表", "接单次数", "涉及订单号（前20）"]
        )
        by_ip: dict[str, dict[str, Any]] = defaultdict(lambda: {"ids": set(), "orders": []})
        for r in claim_rows:
            ip = r.get("accept_ip")
            if not ip:
                continue
            by_ip[ip]["ids"].add(r["booster_id"])
            if len(by_ip[ip]["orders"]) < 20:
                by_ip[ip]["orders"].append(r["order_id"])
        # 账号数多的排前面
        for ip, data in sorted(by_ip.items(), key=lambda kv: -len(kv[1]["ids"])):
            names = [
                f"{profiles.get(bid, {}).get('username', '?')}({bid})"
                for bid in sorted(data["ids"])
            ]
            ws.append(
                [
                    ip,
                    len(data["ids"]),
                    "、".join(names),
                    len(data["orders"]),
                    ",".join(str(o) for o in data["orders"]),
                ]
            )
        self._autosize(ws, [18, 11, 60, 10, 60])

    def _sheet_wallet(self, wb: Workbook, rows: list[dict[str, Any]]) -> None:
        ws = wb.create_sheet("钱包流水")
        self._write_header(
            ws,
            ["时间", "打手ID", "类型", "金额", "变动前", "变动后", "关联订单", "备注"],
        )
        for r in rows:
            ws.append(
                [
                    _dt(r["created_at"]),
                    r["booster_id"],
                    r["type"],
                    r["amount"],
                    r["balance_before"],
                    r["balance_after"],
                    r["order_id"] or "",
                    r["remark"] or "",
                ]
            )
        self._autosize(ws, [20, 9, 32, 11, 11, 11, 11, 40])


def get_risk_export_service(db: AsyncSession) -> RiskExportService:
    return RiskExportService(db)
