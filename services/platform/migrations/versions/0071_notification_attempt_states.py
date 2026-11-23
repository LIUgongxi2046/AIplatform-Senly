from alembic import op

revision = "0071_notification_attempt_states"
down_revision = "0070_handoff_event_ref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION personal.guard_notification_attempt()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Delivery attempt cannot be deleted'; END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.status <> 'Sending' THEN
                    RAISE EXCEPTION 'Delivery attempt must begin in Sending';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.environment_id, NEW.organization_id, NEW.attempt_id, NEW.notification_id,
                NEW.receiver_id, NEW.channel, NEW.started_at) IS DISTINCT FROM
               (OLD.environment_id, OLD.organization_id, OLD.attempt_id, OLD.notification_id,
                OLD.receiver_id, OLD.channel, OLD.started_at)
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
    raise RuntimeError("通知发送状态保护不允许自动降级")
