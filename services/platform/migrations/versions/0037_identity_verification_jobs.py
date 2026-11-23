import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0037_identity_verification_jobs"
down_revision = "0036_assets_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_job",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("request_version", sa.BigInteger(), nullable=False),
        sa.Column("pending_version", sa.BigInteger(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("scope_version", sa.BigInteger(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("scope_snapshot", JSONB(), nullable=False),
        sa.Column("context_snapshot", JSONB(), nullable=False),
        sa.Column("command", JSONB(), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("output_type", sa.String(32), nullable=False, server_default="step_output"),
        sa.Column("output_version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("result_ref", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error", JSONB()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "job_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "pending_version",
            name="verification_grant_version",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", name="verification_run_identity"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "request_version"],
            [
                "identity.managed_revision.environment_id",
                "identity.managed_revision.organization_id",
                "identity.managed_revision.resource_id",
                "identity.managed_revision.version",
            ],
            deferrable=True,
            initially="DEFERRED",
            name="verification_request_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "pending_version"],
            [
                "identity.managed_revision.environment_id",
                "identity.managed_revision.organization_id",
                "identity.managed_revision.resource_id",
                "identity.managed_revision.version",
            ],
            deferrable=True,
            initially="DEFERRED",
            name="verification_pending_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
            name="verification_principal",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="verification_run",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
            name="verification_step",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
            [
                "runtime.job.environment_id",
                "runtime.job.organization_id",
                "runtime.job.run_id",
                "runtime.job.step_id",
                "runtime.job.job_id",
            ],
            name="verification_job_identity",
        ),
        sa.ForeignKeyConstraint(
            [
                "environment_id",
                "organization_id",
                "run_id",
                "output_type",
                "step_id",
                "output_version",
                "result_ref",
            ],
            [
                "runtime.result.environment_id",
                "runtime.result.organization_id",
                "runtime.result.run_id",
                "runtime.result.resource_type",
                "runtime.result.object_id",
                "runtime.result.version",
                "runtime.result.result_ref",
            ],
            name="verification_result",
        ),
        sa.CheckConstraint(
            "request_version>0 AND pending_version=request_version+1 "
            "AND scope_version>0 AND policy_version>0 "
            "AND output_type='step_output' AND output_version=1",
            name="verification_versions",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[a-f0-9]{64}$' AND length(btrim(client_key))>0",
            name="verification_request_identity",
        ),
        sa.CheckConstraint(
            "updated_at>=created_at AND (finished_at IS NULL OR finished_at>=created_at)",
            name="verification_times",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(scope_snapshot)='object' "
            "AND scope_snapshot ?& ARRAY['scope_id','scope_version','environment_id',"
            "'organization_id','membership_id','position_id','purpose','policy_version',"
            "'selected_at','expires_at'] "
            "AND scope_snapshot->>'environment_id'=environment_id::text "
            "AND scope_snapshot->>'organization_id'=organization_id::text "
            "AND scope_snapshot->>'scope_id'=scope_id::text "
            "AND scope_snapshot->>'scope_version'=scope_version::text "
            "AND scope_snapshot->>'policy_version'=policy_version::text) IS TRUE",
            name="verification_scope_snapshot",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(context_snapshot)='object' "
            "AND context_snapshot ?& ARRAY['environment_id','organization_id','resource_id',"
            "'action','purpose','initiator_id','executor_id','department_id',"
            "'responsible_employee_id','cost_center_id','budget_scope_id','delegation_id',"
            "'delegation_approval_ref','grant_id','approval_ref','policy_version',"
            "'initiator_policy_version','checked_at'] "
            "AND context_snapshot->>'environment_id'=environment_id::text "
            "AND context_snapshot->>'organization_id'=organization_id::text "
            "AND context_snapshot->>'executor_id'=principal_id::text "
            "AND context_snapshot->>'policy_version'=policy_version::text "
            "AND context_snapshot->>'purpose'=scope_snapshot->>'purpose') IS TRUE",
            name="verification_context_snapshot",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(command)='object' AND command->>'grant_id'=grant_id::text "
            "AND command->>'request_version'=request_version::text) IS TRUE",
            name="verification_command",
        ),
        sa.CheckConstraint(
            "(state='Pending' AND finished_at IS NULL AND result_ref IS NULL AND error IS NULL) "
            "OR (state='Passed' AND finished_at IS NOT NULL AND result_ref IS NOT NULL "
            "AND error IS NULL) OR (state='Failed' AND finished_at IS NOT NULL "
            "AND error IS NOT NULL "
            "AND jsonb_typeof(error)='object') OR (state IN ('Unknown','Cancelled') "
            "AND finished_at IS NOT NULL)",
            name="verification_state",
        ),
        schema="identity",
    )
    op.create_index(
        "verification_pending",
        "verification_job",
        ["environment_id", "organization_id", "state", "created_at", "job_id"],
        schema="identity",
    )
    op.execute("ALTER TABLE identity.verification_job ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity.verification_job FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY verification_scope ON identity.verification_job USING ("
        "environment_id=nullif(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=nullif(current_setting('senly.organization_id',true),'')::uuid) "
        "WITH CHECK (environment_id=nullif(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=nullif(current_setting('senly.organization_id',true),'')::uuid)"
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.verify_verification_job_transition() RETURNS trigger "
            "LANGUAGE plpgsql SET search_path=pg_catalog,identity AS $fn$ BEGIN "
            "IF TG_OP='DELETE' THEN RAISE EXCEPTION '核查任务记录不能删除'; END IF; "
            "IF (to_jsonb(NEW)-ARRAY['state','result_ref','updated_at','finished_at','error']) "
            "IS DISTINCT FROM "
            "(to_jsonb(OLD)-ARRAY['state','result_ref','updated_at','finished_at','error']) THEN "
            "RAISE EXCEPTION '核查任务原身份与输入不能修改'; END IF; "
            "IF OLD.state<>'Pending' OR NEW.state NOT IN ('Passed','Failed','Unknown','Cancelled') "
            "THEN RAISE EXCEPTION '核查任务状态转换无效'; END IF; RETURN NEW; END $fn$"
        )
    )
    op.execute(
        "CREATE TRIGGER verification_job_transition BEFORE UPDATE OR DELETE "
        "ON identity.verification_job FOR EACH ROW "
        "EXECUTE FUNCTION identity.verify_verification_job_transition()"
    )


def downgrade() -> None:
    raise RuntimeError("身份核查任务及原始依据不能自动降级")
