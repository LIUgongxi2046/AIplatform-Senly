import sqlalchemy as sa
from alembic import op

revision = "0080_notification_outbox"
down_revision = "0079_notification_delivery_time"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_outbox",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "event_id", "notification_id", "receiver_id",
            "audit_ref",
        )),
        sa.Column("attempt_id", sa.Uuid()),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("message_version", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("delivery_status", sa.Text(), nullable=False),
        sa.Column("schema_version", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "notification_id", "message_version", "event_type",
            name="notification_outbox_event_identity",
        ),
        sa.UniqueConstraint("environment_id", "organization_id", "audit_ref"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "notification_id", "receiver_id", "channel"],
            ["personal.notification_message.environment_id",
             "personal.notification_message.organization_id",
             "personal.notification_message.notification_id",
             "personal.notification_message.receiver_id", "personal.notification_message.channel"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "attempt_id", "notification_id", "receiver_id",
             "channel"],
            ["personal.notification_delivery_attempt.environment_id",
             "personal.notification_delivery_attempt.organization_id",
             "personal.notification_delivery_attempt.attempt_id",
             "personal.notification_delivery_attempt.notification_id",
             "personal.notification_delivery_attempt.receiver_id",
             "personal.notification_delivery_attempt.channel"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "audit_ref"],
            ["governance.audit_event.environment_id", "governance.audit_event.organization_id",
             "governance.audit_event.event_id"],
        ),
        sa.CheckConstraint("message_version > 0 AND schema_version='1.0.0'", name="outbox_version"),
        sa.CheckConstraint(
            "(event_type IN ('notification.message.create','notification.read') "
            "AND attempt_id IS NULL) OR (event_type IN ('notification.sent',"
            "'notification.send_unknown','notification.delivered') AND attempt_id IS NOT NULL)",
            name="outbox_event_attempt",
        ),
        schema="personal",
    )
    op.execute("ALTER TABLE personal.notification_outbox ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE personal.notification_outbox FORCE ROW LEVEL SECURITY")
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    op.execute(
        f"CREATE POLICY scoped_access ON personal.notification_outbox USING ({predicate}) "
        f"WITH CHECK ({predicate})"
    )
    op.execute("""
        CREATE FUNCTION personal.guard_notification_outbox() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Notification event cannot be deleted'; END IF;
            IF TG_OP = 'UPDATE' THEN
                IF (to_jsonb(NEW) - 'delivered_at') IS DISTINCT FROM
                   (to_jsonb(OLD) - 'delivered_at') OR OLD.delivered_at IS NOT NULL
                   OR NEW.delivered_at IS NULL THEN
                    RAISE EXCEPTION 'Notification event is immutable';
                END IF;
                RETURN NEW;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM personal.notification_message m
                WHERE m.environment_id=NEW.environment_id AND m.organization_id=NEW.organization_id
                  AND m.notification_id=NEW.notification_id AND m.receiver_id=NEW.receiver_id
                  AND m.channel=NEW.channel AND m.version=NEW.message_version
                  AND m.delivery_status=NEW.delivery_status
            ) OR NOT EXISTS (
                SELECT 1 FROM governance.audit_event a
                WHERE a.environment_id=NEW.environment_id AND a.organization_id=NEW.organization_id
                  AND a.event_id=NEW.audit_ref AND a.resource_id=NEW.notification_id
                  AND a.object_ref='personal.notification_message/' || NEW.notification_id::text
                  AND a.object_version=NEW.message_version AND a.event_type=NEW.event_type
                  AND a.occurred_at=NEW.occurred_at
            ) THEN
                RAISE EXCEPTION 'Notification event does not match message and audit';
            END IF;
            IF NEW.delivered_at IS NOT NULL THEN
                RAISE EXCEPTION 'New notification event cannot already be delivered';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER notification_outbox_guard BEFORE INSERT OR UPDATE OR DELETE "
        "ON personal.notification_outbox FOR EACH ROW "
        "EXECUTE FUNCTION personal.guard_notification_outbox()"
    )


def downgrade() -> None:
    raise RuntimeError("通知事务事件不允许自动降级")
