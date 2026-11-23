from alembic import op

revision = "0074_case_notification_recipient"
down_revision = "0073_identity_source_kind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "notification_outbox_recipient_fk", "notification_outbox", "principal",
        ["environment_id", "recipient_id"], ["environment_id", "principal_id"],
        source_schema="cases", referent_schema="identity",
    )


def downgrade() -> None:
    raise RuntimeError("事项通知接收人身份关联不允许自动降级")
