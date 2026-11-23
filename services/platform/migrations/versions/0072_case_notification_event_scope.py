from alembic import op

revision = "0072_case_notification_scope"
down_revision = "0071_notification_attempt_states"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "business_event_case_scope_identity", "business_event",
        ["environment_id", "organization_id", "case_id", "event_id"], schema="cases",
    )
    op.create_foreign_key(
        "notification_outbox_case_event_scope_fk", "notification_outbox", "business_event",
        ["environment_id", "organization_id", "case_id", "event_id"],
        ["environment_id", "organization_id", "case_id", "event_id"],
        source_schema="cases", referent_schema="cases",
    )


def downgrade() -> None:
    raise RuntimeError("事项通知原事件范围关联不允许自动降级")
