import sqlalchemy as sa
from alembic import op

revision = "0069_notification_attempt_guard"
down_revision = "0068_notification_policy_locks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "notification_attempt_unresolved", "notification_delivery_attempt",
        ["environment_id", "organization_id", "notification_id"], unique=True, schema="personal",
        postgresql_where=sa.text("status IN ('Sending','Unknown')"),
    )
    op.execute("""
        CREATE FUNCTION personal.guard_notification_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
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
            RETURN NEW;
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER notification_attempt_guard BEFORE INSERT OR UPDATE OR DELETE "
        "ON personal.notification_delivery_attempt FOR EACH ROW "
        "EXECUTE FUNCTION personal.guard_notification_attempt()"
    )


def downgrade() -> None:
    raise RuntimeError("通知发送原请求保护不允许自动降级")
