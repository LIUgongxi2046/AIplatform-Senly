import sqlalchemy as sa
from alembic import op

revision = "0094_fulfillment_event_recorded"
down_revision = "0093_fulfillment_approval_lock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "fulfillment_event",
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        schema="fulfillment",
    )
    op.alter_column(
        "fulfillment_event",
        "recorded_at",
        server_default=sa.text("statement_timestamp()"),
        schema="fulfillment",
    )


def downgrade() -> None:
    raise RuntimeError("履约事件的接收时间需要保留")
