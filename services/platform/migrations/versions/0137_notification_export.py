import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0137_notification_export"
down_revision = "0136_workflow_observation_call"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "result_run_identity", "result",
        ["environment_id", "organization_id", "run_id", "result_ref"], schema="runtime",
    )
    op.create_table(
        "notification_export",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "export_id", "snapshot_id", "run_id",
            "step_id", "job_id", "principal_id", "scope_id",
        )),
        sa.Column("session_digest", sa.CHAR(64), nullable=False),
        sa.Column("scope_version", sa.BigInteger(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("authority_hash", sa.CHAR(64), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filters", JSONB, nullable=False),
        sa.Column("session_scope", JSONB, nullable=False),
        sa.Column("authenticated_identity", JSONB, nullable=False),
        sa.Column("execution_context", JSONB, nullable=False),
        sa.Column("item_count", sa.BigInteger(), nullable=False),
        sa.Column("sealed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("result_ref", sa.Uuid()),
        sa.Column("checksum", sa.CHAR(64)),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "export_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "export_id", "principal_id",
            name="notification_export_receiver",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "principal_id", "scope_id", "scope_version",
            "request_key", name="notification_export_request",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "snapshot_id", name="notification_export_snapshot",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", name="notification_export_run",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "session_digest", "principal_id"],
            ["identity.session.environment_id", "identity.session.session_digest",
             "identity.session.principal_id"], name="notification_export_session_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.run_id",
             "runtime.job.step_id", "runtime.job.job_id"], name="notification_export_job_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "result_ref"],
            ["runtime.result.environment_id", "runtime.result.organization_id",
             "runtime.result.run_id", "runtime.result.result_ref"],
            name="notification_export_result_fk",
        ),
        sa.CheckConstraint(
            "scope_version>0 AND policy_version>0 AND item_count>=0", name="export_versions",
        ),
        sa.CheckConstraint(
            "length(btrim(request_key))>0 AND length(btrim(purpose))>0 "
            "AND request_hash ~ '^[a-f0-9]{64}$' AND authority_hash ~ '^[a-f0-9]{64}$'",
            name="export_request",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(filters)='object' AND jsonb_typeof(session_scope)='object' "
            "AND jsonb_typeof(authenticated_identity)='object' "
            "AND jsonb_typeof(execution_context)='object'", name="export_documents",
        ),
        sa.CheckConstraint("state IN ('Pending','Ready','Failed','Unknown')", name="export_state"),
        sa.CheckConstraint(
            "((state='Ready' AND sealed AND result_ref IS NOT NULL "
            "AND checksum ~ '^[a-f0-9]{64}$' AND error IS NULL) OR "
            "(state='Failed' AND sealed AND result_ref IS NULL AND checksum IS NULL "
            "AND jsonb_typeof(error)='object') OR (state='Unknown' AND sealed "
            "AND result_ref IS NULL AND checksum IS NULL AND error IS NULL) OR "
            "(state='Pending' AND result_ref IS NULL AND checksum IS NULL AND error IS NULL)) "
            "IS TRUE",
            name="export_result",
        ),
        schema="personal",
    )
    op.create_table(
        "notification_export_item",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "export_id", "receiver_id", "notification_id",
        )),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("document", JSONB, nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "export_id", "notification_id",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "export_id", "receiver_id"],
            ["personal.notification_export.environment_id",
             "personal.notification_export.organization_id",
             "personal.notification_export.export_id", "personal.notification_export.principal_id"],
            name="notification_export_item_parent_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "notification_id", "receiver_id"],
            ["personal.notification_message.environment_id",
             "personal.notification_message.organization_id",
             "personal.notification_message.notification_id",
             "personal.notification_message.receiver_id"],
            name="notification_export_item_message_fk",
        ),
        sa.CheckConstraint(
            "(version>0 AND jsonb_typeof(document)='object' "
            "AND document->>'kind'='NOTIFICATION' "
            "AND document->>'resource_id'=notification_id::text "
            "AND document->>'version'=version::text AND document->>'receiver_id'=receiver_id::text "
            "AND document->>'environment_id'=environment_id::text "
            "AND document->>'organization_id'=organization_id::text) IS TRUE",
            name="export_item_identity",
        ),
        schema="personal",
    )
    op.create_index(
        "notification_export_pending", "notification_export",
        ["environment_id", "organization_id", "created_at", "export_id"],
        postgresql_where=sa.text("sealed AND state='Pending'"), schema="personal",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for table in ("notification_export", "notification_export_item"):
        op.execute(f"ALTER TABLE personal.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE personal.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_access ON personal.{table} "
                   f"USING ({predicate}) WITH CHECK ({predicate})")
    op.execute("""
        CREATE FUNCTION personal.guard_notification_export() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE actual_count bigint;
        BEGIN
            IF TG_OP='INSERT' THEN
                IF NEW.state<>'Pending' OR NEW.sealed THEN
                    RAISE EXCEPTION 'Export must start unsealed and pending';
                END IF;
                RETURN NEW;
            END IF;
            IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Export cannot be deleted'; END IF;
            IF (to_jsonb(NEW)-ARRAY['sealed','state','result_ref','checksum','error'])
               IS DISTINCT FROM
               (to_jsonb(OLD)-ARRAY['sealed','state','result_ref','checksum','error']) THEN
                RAISE EXCEPTION 'Export identity and snapshot are immutable';
            END IF;
            IF OLD.sealed AND NOT NEW.sealed THEN
                RAISE EXCEPTION 'Export cannot be unsealed';
            END IF;
            IF NOT OLD.sealed AND NEW.sealed THEN
                SELECT count(*) INTO actual_count FROM personal.notification_export_item
                WHERE environment_id=NEW.environment_id AND organization_id=NEW.organization_id
                  AND export_id=NEW.export_id;
                IF actual_count<>NEW.item_count THEN
                    RAISE EXCEPTION 'Export item count differs';
                END IF;
            END IF;
            IF OLD.state IN ('Ready','Failed') OR
               (OLD.state='Unknown' AND NEW.state NOT IN ('Ready','Failed')) THEN
                RAISE EXCEPTION 'Export state transition is invalid';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION personal.guard_notification_export_item() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE is_sealed boolean;
        BEGIN
            IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Export item is immutable'; END IF;
            SELECT sealed INTO is_sealed FROM personal.notification_export
            WHERE environment_id=NEW.environment_id AND organization_id=NEW.organization_id
              AND export_id=NEW.export_id FOR UPDATE;
            IF is_sealed IS DISTINCT FROM false THEN
                RAISE EXCEPTION 'Export is sealed or absent';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER notification_export_guard BEFORE INSERT OR UPDATE OR DELETE "
               "ON personal.notification_export FOR EACH ROW "
               "EXECUTE FUNCTION personal.guard_notification_export()")
    op.execute("CREATE TRIGGER notification_export_item_guard BEFORE INSERT OR UPDATE OR DELETE "
               "ON personal.notification_export_item FOR EACH ROW "
               "EXECUTE FUNCTION personal.guard_notification_export_item()")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_personal_notification') THEN
                GRANT SELECT, INSERT ON personal.notification_export,
                    personal.notification_export_item TO senly_personal_notification;
                GRANT UPDATE (sealed, state, result_ref, checksum, error)
                    ON personal.notification_export TO senly_personal_notification;
            END IF;
        END $$
    """)


def downgrade() -> None:
    raise RuntimeError("通知导出原范围及快照不允许自动降级")
