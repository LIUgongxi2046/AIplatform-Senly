import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0066_personal_notification"
down_revision = "0065_adoption_scope_refs"
branch_labels = None
depends_on = None

SCHEMA = "personal"


def scope() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def create_settings() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS personal")
    op.create_table(
        "notification_settings", *scope(),
        sa.Column("settings_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("current_revision", sa.BigInteger(), nullable=False),
        sa.Column("dispatch_state", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "settings_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "settings_id", "owner_id",
            name="notification_settings_owner_identity",
        ),
        sa.CheckConstraint("current_revision > 0", name="notification_settings_revision_positive"),
        sa.CheckConstraint(
            "dispatch_state IN ('Enabled','Paused')", name="notification_settings_state"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "notification_policy", *scope(),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("environment_mode", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("definition", JSONB(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "policy_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "policy_id", "version"),
        sa.CheckConstraint(
            "kind IN ('ALLOWED_EVENT','OVERDUE','HANDOFF','CHANNEL_EXCEPTION')",
            name="notification_policy_kind",
        ),
        sa.CheckConstraint("environment_mode='SIMULATED'", name="notification_policy_mode"),
        sa.CheckConstraint(
            "version > 0 AND jsonb_typeof(definition)='object' AND valid_until > valid_from",
            name="notification_policy_valid",
        ),
        schema=SCHEMA,
    )


def create_downstream() -> None:
    op.create_table(
        "notification_delivery_attempt", *scope(),
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "attempt_id", "notification_id", "receiver_id",
        )),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("source_request_ref", sa.Text()),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "attempt_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "attempt_id", "notification_id",
            "receiver_id", "channel", name="notification_attempt_delivery_identity",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "channel", "source_request_ref",
            name="notification_attempt_source_request",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "notification_id", "receiver_id", "channel"],
            ["personal.notification_message.environment_id",
             "personal.notification_message.organization_id",
             "personal.notification_message.notification_id",
             "personal.notification_message.receiver_id", "personal.notification_message.channel"],
            name="notification_attempt_message_fk",
        ),
        sa.CheckConstraint(
            "status IN ('Sending','Sent','Delivered','Failed','Unknown')", name="attempt_status"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "notification_delivery_receipt", *scope(),
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "receipt_id", "notification_id", "receiver_id", "attempt_id",
        )),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("source_receipt_ref", sa.Text()),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "receipt_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "attempt_id", name="delivery_receipt_attempt"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "source_receipt_ref",
            name="delivery_receipt_source",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "attempt_id", "notification_id",
             "receiver_id", "channel"],
            ["personal.notification_delivery_attempt.environment_id",
             "personal.notification_delivery_attempt.organization_id",
             "personal.notification_delivery_attempt.attempt_id",
             "personal.notification_delivery_attempt.notification_id",
             "personal.notification_delivery_attempt.receiver_id",
             "personal.notification_delivery_attempt.channel"], name="delivery_receipt_attempt_fk",
        ),
        sa.CheckConstraint(
            "status IN ('Sending','Sent','Delivered','Failed','Unknown')", name="receipt_status"
        ),
        sa.CheckConstraint("jsonb_typeof(evidence_refs)='array'", name="receipt_evidence_array"),
        sa.CheckConstraint(
            "status<>'Delivered' OR (finished_at IS NOT NULL AND source_receipt_ref IS NOT NULL "
            "AND jsonb_array_length(evidence_refs)>0 AND error IS NULL)", name="receipt_delivered",
        ),
        sa.CheckConstraint(
            "status<>'Failed' OR (finished_at IS NOT NULL AND error IS NOT NULL)",
            name="receipt_failed",
        ),
        sa.CheckConstraint(
            "status<>'Sending' OR (finished_at IS NULL AND source_receipt_ref IS NULL)",
            name="receipt_sending",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "notification_read_receipt", *scope(),
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "receipt_id", "notification_id", "read_by", "evidence_ref",
        )),
        sa.Column("displayed_revision", sa.BigInteger(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "receipt_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "notification_id", "read_by",
            name="notification_read_once",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "notification_id", "read_by"],
            ["personal.notification_message.environment_id",
             "personal.notification_message.organization_id",
             "personal.notification_message.notification_id",
             "personal.notification_message.receiver_id"], name="notification_read_message_fk",
        ),
        sa.CheckConstraint("displayed_revision > 0", name="notification_read_revision"),
        schema=SCHEMA,
    )
    op.create_table(
        "notification_command", *scope(),
        sa.Column("executor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("parameter_hash", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "executor_id", "operation", "idempotency_key"
        ),
        sa.CheckConstraint("parameter_hash ~ '^[a-f0-9]{64}$'", name="notification_command_hash"),
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for table in (
        "notification_settings", "notification_policy", "notification_settings_revision",
        "notification_message",
        "notification_delivery_attempt", "notification_delivery_receipt",
        "notification_read_receipt", "notification_command",
    ):
        op.execute(f"ALTER TABLE personal.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE personal.{table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY scoped_access ON personal.{table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
    for table in (
        "notification_settings_revision", "notification_delivery_receipt",
        "notification_read_receipt",
    ):
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON personal.{table} "
            "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
        )
    op.execute("""
        CREATE FUNCTION personal.guard_notification_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Notification cannot be deleted'; END IF;
            IF (to_jsonb(NEW) - ARRAY['dispatch_state','delivery_status','receipt_ref','send_after',
                'sent_at','delivered_at','presentation','content_ref','title','error','updated_at',
                'version']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['dispatch_state','delivery_status','receipt_ref','send_after',
                'sent_at','delivered_at','presentation','content_ref','title','error','updated_at',
                'version']) THEN
                RAISE EXCEPTION 'Notification source and settings are immutable';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER notification_identity_guard BEFORE UPDATE OR DELETE "
        "ON personal.notification_message FOR EACH ROW "
        "EXECUTE FUNCTION personal.guard_notification_identity()"
    )


def create_upstream() -> None:
    op.create_table(
        "notification_settings_revision", *scope(),
        sa.Column("settings_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("definition", JSONB(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "settings_id", "revision"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "settings_id", "owner_id", "revision",
            name="notification_revision_owner_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "settings_id", "owner_id"],
            ["personal.notification_settings.environment_id",
             "personal.notification_settings.organization_id",
             "personal.notification_settings.settings_id",
             "personal.notification_settings.owner_id"],
            name="notification_revision_settings_fk",
        ),
        sa.CheckConstraint(
            "revision > 0 AND jsonb_typeof(definition)='object'", name="revision_valid"
        ),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "notification_settings_current_fk", "notification_settings",
        "notification_settings_revision",
        ["environment_id", "organization_id", "settings_id", "owner_id", "current_revision"],
        ["environment_id", "organization_id", "settings_id", "owner_id", "revision"],
        source_schema=SCHEMA, referent_schema=SCHEMA, deferrable=True, initially="DEFERRED",
    )
    op.create_table(
        "notification_message", *scope(),
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "notification_id", "receiver_id", "event_id", "settings_id", "source_resource_id",
            "created_by",
        )),
        sa.Column("settings_revision", sa.BigInteger(), nullable=False),
        sa.Column("source_run_id", sa.Uuid()),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("source_occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deduplication_hash", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("dispatch_state", sa.Text(), nullable=False),
        sa.Column("delivery_status", sa.Text(), nullable=False),
        sa.Column("receipt_ref", sa.Text()),
        sa.Column("send_after", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("presentation", sa.Text(), nullable=False),
        sa.Column("content_ref", sa.Text()),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "notification_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "event_id", "source_kind", "source_resource_id",
            "source_version", "receiver_id", "channel",
            name="notification_event_receiver_channel",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "notification_id", "receiver_id", "channel",
            name="notification_message_delivery_identity",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "notification_id", "receiver_id",
            name="notification_message_receiver_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "settings_id", "receiver_id",
             "settings_revision"],
            ["personal.notification_settings_revision.environment_id",
             "personal.notification_settings_revision.organization_id",
             "personal.notification_settings_revision.settings_id",
             "personal.notification_settings_revision.owner_id",
             "personal.notification_settings_revision.revision"],
            name="notification_settings_revision_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "source_run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="notification_source_run_fk",
        ),
        sa.CheckConstraint("source_kind IN ('RUN','WAIT','CASE')", name="notification_source_kind"),
        sa.CheckConstraint(
            "event_type IN ('TASK_COMPLETED','HUMAN_REQUIRED','BUDGET_WARNING','OVERDUE',"
            "'HANDOFF_RECEIVED','HANDOFF_RETURNED','HANDOFF_CLOSED','CHANNEL_RECEIPT_EXCEPTION')",
            name="notification_event_type",
        ),
        sa.CheckConstraint(
            "source_kind='CASE' OR source_run_id IS NOT NULL", name="notification_source_run"
        ),
        sa.CheckConstraint("source_version > 0 AND version > 0", name="notification_versions"),
        sa.CheckConstraint("deduplication_hash ~ '^[a-f0-9]{64}$'", name="notification_hash"),
        sa.CheckConstraint("channel IN ('WORKBENCH','HEYSENLY')", name="notification_channel"),
        sa.CheckConstraint("dispatch_state IN ('Enabled','Paused')", name="notification_dispatch"),
        sa.CheckConstraint(
            "delivery_status IN ('Pending','Deferred','Sent','Delivered','Failed','Unknown',"
            "'Suppressed')",
            name="notification_delivery_status",
        ),
        sa.CheckConstraint(
            "(presentation='PRESENCE_ONLY' AND content_ref IS NULL) OR "
            "(presentation='FULL' AND content_ref IS NOT NULL)", name="notification_presentation",
        ),
        sa.CheckConstraint(
            "(delivery_status='Delivered' AND receipt_ref IS NOT NULL AND sent_at IS NOT NULL "
            "AND delivered_at IS NOT NULL) OR "
            "(delivery_status<>'Delivered' AND delivered_at IS NULL)",
            name="notification_delivery_evidence",
        ),
        sa.CheckConstraint(
            "delivery_status<>'Sent' OR sent_at IS NOT NULL", name="notification_sent"
        ),
        sa.CheckConstraint(
            "delivery_status<>'Failed' OR error IS NOT NULL", name="notification_error"
        ),
        schema=SCHEMA,
    )


def upgrade() -> None:
    create_settings()
    create_upstream()
    create_downstream()


def downgrade() -> None:
    raise RuntimeError("个人通知记录不允许自动降级")
