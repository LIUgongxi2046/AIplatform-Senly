import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0055_identity_directory_export"
down_revision = "0054_domain_scope_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "directory_export",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "export_id", "run_id", "step_id",
            "job_id", "snapshot_id", "principal_id",
        )),
        sa.Column("resource_kind", sa.String(32), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("scope_version", sa.BigInteger(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        *(sa.Column(name, JSONB(), nullable=False) for name in (
            "filters", "selected_ids", "items", "authenticated_identity", "execution_context",
        )),
        sa.Column("session_scope", JSONB(none_as_null=True)),
        sa.Column("authority_hash", sa.CHAR(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("result_ref", sa.Text()),
        sa.Column("checksum", sa.String(128)),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "export_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "principal_id", "resource_kind", "request_key",
            name="directory_export_request",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
            name="directory_export_principal",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="directory_export_run",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            ["runtime.step.environment_id", "runtime.step.organization_id",
             "runtime.step.run_id", "runtime.step.step_id"], name="directory_export_step",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.run_id",
             "runtime.job.step_id", "runtime.job.job_id"], name="directory_export_job",
        ),
        sa.CheckConstraint(
            "resource_kind IN ('organizations','identity-mappings',"
            "'workspaces','credential-references')", name="directory_export_resource_kind",
        ),
        sa.CheckConstraint(
            "state IN ('Pending','Ready','Failed','Unknown')", name="directory_export_state"
        ),
        sa.CheckConstraint(
            "((state = 'Ready' AND length(btrim(result_ref)) > 0 "
            "AND checksum ~ '^[a-f0-9]{64}$' AND error IS NULL) "
            "OR (state = 'Failed' AND error IS NOT NULL AND result_ref IS NULL "
            "AND checksum IS NULL) OR (state IN ('Pending','Unknown') "
            "AND result_ref IS NULL AND checksum IS NULL AND error IS NULL)) IS TRUE",
            name="directory_export_result",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[a-f0-9]{64}$' AND authority_hash ~ '^[a-f0-9]{64}$' "
            "AND scope_version > 0 AND policy_version > 0", name="directory_export_hashes",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(filters)='object' AND jsonb_typeof(selected_ids)='array' "
            "AND jsonb_typeof(items)='array' AND jsonb_typeof(authenticated_identity)='object' "
            "AND jsonb_typeof(execution_context)='object' "
            "AND (session_scope IS NULL OR jsonb_typeof(session_scope)='object') "
            "AND (error IS NULL OR jsonb_typeof(error)='object')",
            name="directory_export_json_types",
        ),
        schema="identity",
    )
    op.execute("ALTER TABLE identity.directory_export ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity.directory_export FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY directory_export_scope ON identity.directory_export USING ("
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
        "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
    )
    op.execute("""
        CREATE FUNCTION identity.guard_directory_export() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Directory export cannot be deleted'; END IF;
            IF (to_jsonb(NEW) - ARRAY['state','result_ref','checksum','error']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['state','result_ref','checksum','error']) THEN
                RAISE EXCEPTION 'Directory export identity is immutable';
            END IF;
            IF OLD.state <> 'Pending' OR NEW.state NOT IN ('Ready','Failed','Unknown') THEN
                RAISE EXCEPTION 'Directory export transition is invalid';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER directory_export_guard BEFORE UPDATE OR DELETE "
        "ON identity.directory_export FOR EACH ROW "
        "EXECUTE FUNCTION identity.guard_directory_export()"
    )


def downgrade() -> None:
    raise RuntimeError("身份目录导出记录不允许自动降级")
