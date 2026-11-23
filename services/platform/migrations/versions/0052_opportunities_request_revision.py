import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0052_opportunities_request"
down_revision = "0051_suppliers_domain"
branch_labels = None
depends_on = None

SCHEMA = "opportunities"


def upgrade() -> None:
    op.create_table(
        "service_request_revision",
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("acceptance", sa.Text(), nullable=False),
        sa.Column("attachments", postgresql.JSONB(), nullable=False),
        sa.Column("criteria", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "request_id",
            "revision",
            name="service_request_revision_identity",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("service_request_revision", schema=SCHEMA)
