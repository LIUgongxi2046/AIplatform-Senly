import sqlalchemy as sa
from alembic import op

revision = "0077_notification_session"
down_revision = "0076_notification_consume_states"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "notification_delivery_attempt", sa.Column("recipient_session_digest", sa.Text()),
        schema="personal",
    )
    op.create_foreign_key(
        "notification_attempt_session_fk", "notification_delivery_attempt", "session",
        ["environment_id", "recipient_session_digest", "receiver_id"],
        ["environment_id", "session_digest", "principal_id"],
        source_schema="personal", referent_schema="identity",
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION personal.guard_notification_attempt()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Delivery attempt cannot be deleted'; END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.status <> 'Sending' THEN
                    RAISE EXCEPTION 'Delivery attempt must begin in Sending';
                END IF;
                IF NEW.channel = 'WORKBENCH' AND NEW.recipient_session_digest IS NULL THEN
                    RAISE EXCEPTION 'Workbench delivery requires recipient session';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.environment_id, NEW.organization_id, NEW.attempt_id, NEW.notification_id,
                NEW.receiver_id, NEW.channel, NEW.started_at, NEW.recipient_session_digest)
                IS DISTINCT FROM
               (OLD.environment_id, OLD.organization_id, OLD.attempt_id, OLD.notification_id,
                OLD.receiver_id, OLD.channel, OLD.started_at, OLD.recipient_session_digest)
                OR (OLD.source_request_ref IS NOT NULL AND
                    NEW.source_request_ref IS DISTINCT FROM OLD.source_request_ref) THEN
                RAISE EXCEPTION 'Delivery attempt identity is immutable';
            END IF;
            IF (OLD.status IN ('Unknown','Sent') AND NEW.status='Sending')
                OR (OLD.status='Sent' AND NEW.status='Unknown')
                OR (OLD.status IN ('Delivered','Failed') AND NEW IS DISTINCT FROM OLD) THEN
                RAISE EXCEPTION 'Delivery attempt state transition is invalid';
            END IF;
            RETURN NEW;
        END;
        $$
    """)


def downgrade() -> None:
    raise RuntimeError("通知接收会话关联不允许自动降级")
