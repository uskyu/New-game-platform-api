"""提现支付密码、独立停用开关、后台操作记录。"""

import sqlalchemy as sa
from alembic import op

revision = "091_payment_protection"
down_revision = "090_history_leaderboard"
branch_labels = None
depends_on = None

SWITCHES = ("payment_password_enabled", "wechat_payment_change_enabled", "admin_payment_reset_enabled")


def upgrade() -> None:
    for key in SWITCHES:
        op.add_column("withdrawal_rule_settings", sa.Column(key, sa.Boolean(), nullable=False, server_default="1"))
    op.add_column("withdrawal_rule_settings", sa.Column("payment_policy_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("payment_password_hash", sa.String(255)))
    op.add_column("users", sa.Column("payment_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("payment_reset_hash", sa.String(255)))
    op.add_column("users", sa.Column("payment_reset_expires_at", sa.DateTime()))
    op.add_column("users", sa.Column("payment_change_blocked", sa.Boolean(), nullable=False, server_default="0"))
    op.create_table(
        "feature_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("admin_id", sa.Integer(), nullable=False),
        sa.Column("target_user_id", sa.Integer()),
        sa.Column("feature", sa.String(64), nullable=False),
        sa.Column("previous_value", sa.Boolean()),
        sa.Column("new_value", sa.Boolean()),
        sa.Column("reason", sa.String(255)),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("feature_audit")
    for key in ("payment_change_blocked", "payment_reset_expires_at", "payment_reset_hash", "payment_version", "payment_password_hash"):
        op.drop_column("users", key)
    for key in ("payment_policy_version", *SWITCHES):
        op.drop_column("withdrawal_rule_settings", key)
