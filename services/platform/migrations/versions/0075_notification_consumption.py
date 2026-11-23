import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0075_notification_consumption"
down_revision = "0074_case_notification_recipient"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_consumption",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "event_id", "receiver_id",
            "source_resource_id", "run_id", "step_id", "job_id",
        )),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "source_kind", "event_id",
            "source_resource_id", "source_version", "receiver_id",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.run_id",
             "runtime.job.step_id", "runtime.job.job_id"], name="notification_consumption_job_fk",
        ),
        sa.CheckConstraint("source_kind IN ('RUN','WAIT','CASE')", name="consumption_source_kind"),
        sa.CheckConstraint("source_version > 0", name="consumption_source_version"),
        sa.CheckConstraint(
            "state IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','REJECTED','UNKNOWN')",
            name="consumption_state",
        ),
        sa.CheckConstraint(
            "(error IS NULL OR jsonb_typeof(error)='object') AND "
            "(state NOT IN ('FAILED','REJECTED') OR error IS NOT NULL)", name="consumption_error",
        ),
        sa.CheckConstraint("updated_at >= created_at", name="consumption_times"),
        schema="personal",
    )
    op.execute("ALTER TABLE personal.notification_consumption ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE personal.notification_consumption FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY scoped_access ON personal.notification_consumption USING ("
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
        "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
    )
    op.execute("""
        CREATE FUNCTION personal.guard_notification_consumption() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Consumption cannot be deleted'; END IF;
            IF (to_jsonb(NEW) - ARRAY['state','error','updated_at']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['state','error','updated_at']) THEN
                RAISE EXCEPTION 'Consumption source and job are immutable';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER notification_consumption_guard BEFORE UPDATE OR DELETE "
        "ON personal.notification_consumption FOR EACH ROW "
        "EXECUTE FUNCTION personal.guard_notification_consumption()"
    )


def downgrade() -> None:
    raise RuntimeError("通知消费原任务关联不允许自动降级")
