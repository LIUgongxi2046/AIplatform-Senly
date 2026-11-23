import sqlalchemy as sa
from alembic import op

revision = "0031_identity_receipt_audit"
down_revision = "0030_identity_receipt_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "effect_receipt_audit",
        "effect_receipt",
        "audit_event",
        ["environment_id", "organization_id", "audit_event_id"],
        ["environment_id", "organization_id", "event_id"],
        source_schema="identity",
        referent_schema="governance",
    )


def downgrade() -> None:
    raise RuntimeError("身份授权回执审计引用不允许自动降级")
