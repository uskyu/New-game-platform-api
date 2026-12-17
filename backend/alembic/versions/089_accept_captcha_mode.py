"""接单验证方式三档（无 / 本站图形码 / 第三方人机验证）

Revision ID: 089_accept_captcha_mode
Revises: 088_claim_evidence
Create Date: 2026-12-17 00:00:00.000000

老板 2026-12-17：后台接单验证要变成三选一，而不是单个开关：
- ``NONE``        接单不验证
- ``SELF_HOSTED`` 用本站图形验证码（现有 Pillow 方案）
- ``THIRD_PARTY`` 用第三方人机验证（壹云 hv，服务端 siteverify 核验）

旧列 ``accept_captcha_enabled`` 保留不删：写入时同步（mode != NONE →
enabled=1），让上一发布版本仍能按旧逻辑工作，便于快速回滚。
迁移把现存布尔值无损映射成模式：1→SELF_HOSTED，0→NONE。

纯 ADD COLUMN + 一条 UPDATE，不涉及索引/默认值变更，MySQL 8.2 安全。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "089_accept_captcha_mode"
down_revision: str | None = "088_claim_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column(
            "accept_captcha_mode",
            sa.String(length=20),
            nullable=False,
            server_default="NONE",
            comment="接单验证方式：NONE/SELF_HOSTED/THIRD_PARTY",
        ),
    )
    # 无损承接旧开关：原来开图形码的站保持 SELF_HOSTED，关着的保持 NONE。
    op.execute(
        "UPDATE site_settings SET accept_captcha_mode = "
        "CASE WHEN accept_captcha_enabled = 1 THEN 'SELF_HOSTED' ELSE 'NONE' END"
    )


def downgrade() -> None:
    op.drop_column("site_settings", "accept_captcha_mode")
