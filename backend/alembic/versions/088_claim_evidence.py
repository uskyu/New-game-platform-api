"""接单时记录来源 IP 与验证码过码耗时（嫌疑排查证据采集）

Revision ID: 088_claim_evidence
Revises: 087_site_qr_codes
Create Date: 2026-12-12 00:00:00.000000

老板 2026-12-12 要求「嫌疑页面导出时间段内的详细数据，让 AI 直接分析」。
现有的 order_claims 只有时间戳，导出的文件喂给 AI 缺两条最硬的证据：

1. ``accept_ip`` —— 接单瞬间的真实客户端 IP。目前只有登录会话表
   ``user_sessions.ip_address``，一个账号可能多设备登录，无法定位「这一单是
   从哪个 IP 抢的」，也就算不出「多个账号共用同一机房 IP」。
2. ``captcha_elapsed_ms`` —— 从验证码签发到校验通过的毫秒数。验证码本身存在
   进程内存、校验后即销毁，不落库就永远拿不到「0-1 秒过码」这条铁证。

两列都 nullable 且无默认值：历史数据为 NULL（老单没有采集），后台导出时
按「未采集」展示，不伪造 0。纯 ADD COLUMN，不触发 MySQL 表重写。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "088_claim_evidence"
down_revision: str | None = "087_site_qr_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_claims",
        sa.Column(
            "accept_ip",
            sa.String(length=64),
            nullable=True,
            comment="接单瞬间的真实客户端 IP（历史数据为 NULL）",
        ),
    )
    op.add_column(
        "order_claims",
        sa.Column(
            "captcha_elapsed_ms",
            sa.Integer(),
            nullable=True,
            comment="验证码签发到校验通过的毫秒数；未开启验证码或历史数据为 NULL",
        ),
    )


def downgrade() -> None:
    op.drop_column("order_claims", "captcha_elapsed_ms")
    op.drop_column("order_claims", "accept_ip")
