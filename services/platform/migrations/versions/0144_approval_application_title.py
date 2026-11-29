import sqlalchemy as sa
from alembic import op

revision = "0144_approval_application_title"
down_revision = "0143_admin_rbac"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "approval_application",
        sa.Column("title", sa.String(length=200), nullable=True),
        schema="operations",
    )


def downgrade() -> None:
    op.drop_column("approval_application", "title", schema="operations")
