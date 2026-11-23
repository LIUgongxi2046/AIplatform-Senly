from alembic import op

revision = "0079_notification_delivery_time"
down_revision = "0078_delivery_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "notification_delivery_evidence", "notification_message", schema="personal"
    )
    op.create_check_constraint(
        "notification_delivery_evidence", "notification_message",
        "(delivery_status='Delivered' AND receipt_ref IS NOT NULL AND delivered_at IS NOT NULL) "
        "OR (delivery_status<>'Delivered' AND delivered_at IS NULL)", schema="personal",
    )


def downgrade() -> None:
    raise RuntimeError("通知送达时间证据不允许自动降级")
