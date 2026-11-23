import sqlalchemy as sa
from alembic import op

revision = "0098_access_grant_change_reason"
down_revision = "0097_access_grant_worker"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "access_grant_command",
        sa.Column("reason", sa.String(2000)),
        schema="tooling",
    )
    op.create_check_constraint(
        "access_command_reason",
        "access_grant_command",
        "reason IS NULL OR reason ~ '[^[:space:]]'",
        schema="tooling",
    )


def downgrade() -> None:
    raise RuntimeError("访问授权变更依据不允许自动删除")
