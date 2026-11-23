from alembic import op

revision = "0076_notification_consume_states"
down_revision = "0075_notification_consumption"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION personal.guard_notification_consumption() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Consumption cannot be deleted'; END IF;
            IF (to_jsonb(NEW) - ARRAY['state','error','updated_at']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['state','error','updated_at']) THEN
                RAISE EXCEPTION 'Consumption source and job are immutable';
            END IF;
            IF OLD.state='UNKNOWN' AND NEW.state NOT IN ('UNKNOWN','SUCCEEDED','FAILED') THEN
                RAISE EXCEPTION 'Unknown consumption cannot resume execution';
            END IF;
            RETURN NEW;
        END;
        $$
    """)


def downgrade() -> None:
    raise RuntimeError("通知未知结果状态保护不允许自动降级")
