import sqlalchemy as sa
from alembic import op

revision = "0078_delivery_confirmation"
down_revision = "0077_notification_session"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("delivery_run_id", "delivery_step_id", "delivery_job_id"):
        op.add_column(
            "notification_delivery_attempt", sa.Column(name, sa.Uuid()), schema="personal"
        )
    op.create_check_constraint(
        "notification_attempt_job_complete", "notification_delivery_attempt",
        "(delivery_run_id IS NULL AND delivery_step_id IS NULL AND delivery_job_id IS NULL) OR "
        "(delivery_run_id IS NOT NULL AND delivery_step_id IS NOT NULL "
        "AND delivery_job_id IS NOT NULL)",
        schema="personal",
    )
    op.create_foreign_key(
        "notification_attempt_job_fk", "notification_delivery_attempt", "job",
        ["environment_id", "organization_id", "delivery_run_id", "delivery_step_id",
         "delivery_job_id"],
        ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
        source_schema="personal", referent_schema="runtime",
    )
    op.create_unique_constraint(
        "notification_attempt_job_unique", "notification_delivery_attempt",
        ["environment_id", "organization_id", "delivery_job_id"], schema="personal",
    )
    op.create_unique_constraint(
        "notification_attempt_confirmation_identity", "notification_delivery_attempt",
        ["environment_id", "organization_id", "attempt_id", "notification_id", "receiver_id",
         "channel", "recipient_session_digest", "source_request_ref"], schema="personal",
    )
    op.create_table(
        "notification_delivery_confirmation",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "confirmation_id", "notification_id",
            "receiver_id", "attempt_id",
        )),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("recipient_session_digest", sa.Text(), nullable=False),
        sa.Column("source_request_ref", sa.Text(), nullable=False),
        sa.Column("displayed_revision", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("parameter_hash", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "confirmation_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "receiver_id", "idempotency_key"),
        sa.UniqueConstraint("environment_id", "organization_id", "attempt_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "attempt_id", "notification_id", "receiver_id",
             "channel", "recipient_session_digest", "source_request_ref"],
            ["personal.notification_delivery_attempt.environment_id",
             "personal.notification_delivery_attempt.organization_id",
             "personal.notification_delivery_attempt.attempt_id",
             "personal.notification_delivery_attempt.notification_id",
             "personal.notification_delivery_attempt.receiver_id",
             "personal.notification_delivery_attempt.channel",
             "personal.notification_delivery_attempt.recipient_session_digest",
             "personal.notification_delivery_attempt.source_request_ref"],
            name="notification_confirmation_attempt_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "recipient_session_digest", "receiver_id"],
            ["identity.session.environment_id", "identity.session.session_digest",
             "identity.session.principal_id"], name="notification_confirmation_session_fk",
        ),
        sa.CheckConstraint(
            "channel='WORKBENCH' AND displayed_revision > 0", name="confirmation_fields"
        ),
        sa.CheckConstraint(
            "parameter_hash ~ '^[a-f0-9]{64}$' AND length(btrim(idempotency_key)) > 0 "
            "AND length(btrim(source_request_ref)) > 0", name="confirmation_request",
        ),
        schema="personal",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    op.execute("ALTER TABLE personal.notification_delivery_confirmation ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE personal.notification_delivery_confirmation FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY scoped_access ON personal.notification_delivery_confirmation "
        f"USING ({predicate}) WITH CHECK ({predicate})"
    )
    op.execute(
        "CREATE TRIGGER notification_confirmation_immutable BEFORE UPDATE OR DELETE "
        "ON personal.notification_delivery_confirmation FOR EACH ROW "
        "EXECUTE FUNCTION metering.reject_mutation()"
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
                IF NEW.channel = 'WORKBENCH' AND (NEW.recipient_session_digest IS NULL
                    OR NEW.delivery_run_id IS NULL OR NEW.delivery_step_id IS NULL
                    OR NEW.delivery_job_id IS NULL) THEN
                    RAISE EXCEPTION 'Workbench delivery requires recipient session and job';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.environment_id, NEW.organization_id, NEW.attempt_id, NEW.notification_id,
                NEW.receiver_id, NEW.channel, NEW.started_at, NEW.recipient_session_digest,
                NEW.delivery_run_id, NEW.delivery_step_id, NEW.delivery_job_id) IS DISTINCT FROM
               (OLD.environment_id, OLD.organization_id, OLD.attempt_id, OLD.notification_id,
                OLD.receiver_id, OLD.channel, OLD.started_at, OLD.recipient_session_digest,
                OLD.delivery_run_id, OLD.delivery_step_id, OLD.delivery_job_id)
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
    raise RuntimeError("通知发送与确认关联不允许自动降级")
