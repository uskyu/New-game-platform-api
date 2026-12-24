"""发起售后默认至少上传一张凭证，历史记录不变。"""

import sqlalchemy as sa
from alembic import op

revision = "092_after_sale_proof"
down_revision = "091_payment_protection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("after_sale_proof_required", sa.Boolean(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "after_sale_proof_required")
