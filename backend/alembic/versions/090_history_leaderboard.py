"""打手主页往来接单记录与大厅排行榜开关。"""

import sqlalchemy as sa
from alembic import op

revision = "090_history_leaderboard"
down_revision = "089_accept_captcha_mode"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("claim_history_enabled", "leaderboard_enabled"):
        op.add_column(
            "site_settings", sa.Column(name, sa.Boolean(), nullable=False, server_default="1")
        )


def downgrade() -> None:
    op.drop_column("site_settings", "leaderboard_enabled")
    op.drop_column("site_settings", "claim_history_enabled")
