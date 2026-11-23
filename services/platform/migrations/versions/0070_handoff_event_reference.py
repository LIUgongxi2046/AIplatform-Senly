import sqlalchemy as sa
from alembic import op

revision = "0070_handoff_event_ref"
down_revision = "0069_notification_attempt_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "handoff_case_scope_identity", "handoff",
        ["environment_id", "organization_id", "case_id", "handoff_id"], schema="cases",
    )
    op.add_column("business_event", sa.Column("handoff_id", sa.Uuid()), schema="cases")
    op.create_foreign_key(
        "business_event_handoff_scope_fk", "business_event", "handoff",
        ["environment_id", "organization_id", "case_id", "handoff_id"],
        ["environment_id", "organization_id", "case_id", "handoff_id"],
        source_schema="cases", referent_schema="cases",
    )


def downgrade() -> None:
    raise RuntimeError("交接事件原始关联不允许自动降级")
