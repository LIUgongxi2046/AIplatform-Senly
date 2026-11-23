import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0085_access_grant_records"
down_revision = "0084_model_verify_execution"
branch_labels = None
depends_on = None


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def scope_check() -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "environment_id=environment_id::uuid::text AND organization_id=organization_id::uuid::text",
        name="canonical_scope",
    )


def upgrade() -> None:
    op.create_table(
        "access_grant_record",
        *scope_columns(),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("resource_kind", sa.String(4), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("api_resource_id", sa.Uuid()),
        sa.Column("tool_resource_id", sa.Uuid()),
        sa.Column("resource_revision", sa.BigInteger(), nullable=False),
        sa.Column("consumer_kind", sa.String(16), nullable=False),
        sa.Column("consumer_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("enforcement_state", sa.String(16), nullable=False),
        sa.Column("verification_state", sa.String(24), nullable=False),
        sa.Column("effective", sa.Boolean(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "grant_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "consumer_kind",
            "consumer_id",
            name="access_record_consumer_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "api_resource_id"],
            [
                "tooling.api_registry.environment_id",
                "tooling.api_registry.organization_id",
                "tooling.api_registry.resource_id",
            ],
            name="access_record_api_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "tool_resource_id"],
            [
                "tooling.tool.environment_id",
                "tooling.tool.organization_id",
                "tooling.tool.resource_id",
            ],
            name="access_record_tool_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "(resource_kind='API' AND api_resource_id IS NOT NULL "
            "AND api_resource_id=resource_id AND tool_resource_id IS NULL) "
            "OR (resource_kind='TOOL' AND tool_resource_id IS NOT NULL "
            "AND tool_resource_id=resource_id AND api_resource_id IS NULL)",
            name="access_record_target",
        ),
        sa.CheckConstraint(
            "version>0 AND resource_revision>0 AND updated_at>=created_at "
            "AND consumer_kind IN ('PROJECT','TEAM','APPLICATION','SERVICE') "
            "AND status IN ('Draft','Pending','Approved','Rejected','Revoked',"
            "'Expired','Superseded') "
            "AND enforcement_state IN ('ENABLED','DISABLED') "
            "AND verification_state IN ('NOT_RUN','Pending','Passed','Failed','Unknown') "
            "AND (enforcement_state<>'ENABLED' OR (status='Approved' "
            "AND verification_state='Passed' AND payload->>'verification_ref' IS NOT NULL "
            "AND payload->>'policy_version' IS NOT NULL)) "
            "AND (NOT effective OR (status='Approved' AND enforcement_state='ENABLED' "
            "AND verification_state='Passed' AND payload->>'verification_ref' IS NOT NULL "
            "AND payload->>'policy_version' IS NOT NULL))",
            name="access_record_state",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(payload)='object' AND payload->>'environment_id'=environment_id "
            "AND payload->>'organization_id'=organization_id "
            "AND payload->>'grant_id'=grant_id::text "
            "AND payload->>'version'=version::text AND payload->>'status'=status "
            "AND payload->>'enforcement_state'=enforcement_state "
            "AND payload->>'verification_state'=verification_state "
            "AND payload->'effective'=to_jsonb(effective) "
            "AND payload#>>'{definition,resource_kind}'=resource_kind "
            "AND payload#>>'{definition,resource_id}'=resource_id::text "
            "AND payload#>>'{definition,resource_revision}'=resource_revision::text "
            "AND payload#>>'{definition,consumer,kind}'=consumer_kind "
            "AND payload#>>'{definition,consumer,consumer_id}'=consumer_id::text "
            "AND payload->>'created_by'=created_by::text "
            "AND payload->>'requested_by'=created_by::text "
            "AND (payload->>'created_at')::timestamptz=created_at "
            "AND (payload->>'updated_at')::timestamptz=updated_at) IS TRUE",
            name="access_record_payload",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_revision",
        *scope_columns(),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "grant_id", "version"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "event_id", name="access_revision_event"
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "version",
            "event_id",
            name="access_revision_event_binding",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id"],
            [
                "tooling.access_grant_record.environment_id",
                "tooling.access_grant_record.organization_id",
                "tooling.access_grant_record.grant_id",
            ],
            name="access_revision_record_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "(version>0 AND length(btrim(operation))>0 AND jsonb_typeof(payload)='object' "
            "AND payload->>'environment_id'=environment_id "
            "AND payload->>'organization_id'=organization_id "
            "AND payload->>'grant_id'=grant_id::text "
            "AND payload->>'version'=version::text) IS TRUE",
            name="access_revision_valid",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_command",
        *scope_columns(),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.CHAR(64), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "actor_id", "operation", "idempotency_key"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "result_version"],
            [
                "tooling.access_grant_revision.environment_id",
                "tooling.access_grant_revision.organization_id",
                "tooling.access_grant_revision.grant_id",
                "tooling.access_grant_revision.version",
            ],
            name="access_command_revision_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "result_version>0 AND length(btrim(operation))>0 AND length(btrim(idempotency_key))>0 "
            "AND request_digest ~ '^[a-f0-9]{64}$'",
            name="access_command_valid",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_consumer_receipt",
        *scope_columns(),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("consumer_kind", sa.String(16), nullable=False),
        sa.Column("consumer_id", sa.Uuid(), nullable=False),
        sa.Column("receipt_version", sa.BigInteger(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("verification_ref", sa.Uuid()),
        sa.Column("error", JSONB()),
        sa.Column("audit_event_id", sa.Uuid(), nullable=False),
        sa.Column("enforced_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("supersedes_receipt_id", sa.Uuid()),
        sa.PrimaryKeyConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "policy_version",
            "consumer_kind",
            "consumer_id",
            "receipt_version",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "receipt_id", name="access_receipt_id"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "consumer_kind", "consumer_id"],
            [
                "tooling.access_grant_record.environment_id",
                "tooling.access_grant_record.organization_id",
                "tooling.access_grant_record.grant_id",
                "tooling.access_grant_record.consumer_kind",
                "tooling.access_grant_record.consumer_id",
            ],
            name="access_receipt_grant_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "supersedes_receipt_id"],
            [
                "tooling.access_grant_consumer_receipt.environment_id",
                "tooling.access_grant_consumer_receipt.organization_id",
                "tooling.access_grant_consumer_receipt.receipt_id",
            ],
            name="access_receipt_prior_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "policy_version>0 AND receipt_version>0 "
            "AND consumer_kind IN ('PROJECT','TEAM','APPLICATION','SERVICE') "
            "AND operation IN ('ENABLE','DISABLE','REVOKE') "
            "AND state IN ('Pending','Applied','Failed','Unknown') "
            "AND (state<>'Applied' OR (enforced_at IS NOT NULL AND verification_ref IS NOT NULL "
            "AND error IS NULL)) AND (state<>'Failed' OR error IS NOT NULL) "
            "AND (state NOT IN ('Pending','Unknown') OR enforced_at IS NULL)",
            name="access_receipt_valid",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_verification_request",
        *scope_columns(),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("request_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_ref", sa.Uuid(), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("runtime_environment_id", sa.Uuid(), nullable=False),
        sa.Column("runtime_organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "grant_id", "request_version"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "step_id",
            "job_id",
            name="access_verify_request_execution",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "request_version",
            "profile_ref",
            "scope_ref",
            name="access_verify_request_profile_scope",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "request_version"],
            [
                "tooling.access_grant_revision.environment_id",
                "tooling.access_grant_revision.organization_id",
                "tooling.access_grant_revision.grant_id",
                "tooling.access_grant_revision.version",
            ],
            name="access_verify_request_revision_fk",
        ),
        sa.ForeignKeyConstraint(
            ["runtime_environment_id", "runtime_organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="access_verify_request_run_fk",
        ),
        sa.ForeignKeyConstraint(
            ["runtime_environment_id", "runtime_organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
            name="access_verify_request_step_fk",
        ),
        sa.ForeignKeyConstraint(
            ["runtime_environment_id", "runtime_organization_id", "run_id", "step_id", "job_id"],
            [
                "runtime.job.environment_id",
                "runtime.job.organization_id",
                "runtime.job.run_id",
                "runtime.job.step_id",
                "runtime.job.job_id",
            ],
            name="access_verify_request_job_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "request_version>0 AND runtime_environment_id::text=environment_id "
            "AND runtime_organization_id::text=organization_id",
            name="access_verify_request_scope",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_verification",
        *scope_columns(),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("verification_ref", sa.Uuid(), nullable=False),
        sa.Column("request_version", sa.BigInteger(), nullable=False),
        sa.Column("source_check_ref", sa.Uuid(), nullable=False),
        sa.Column("profile_ref", sa.Uuid(), nullable=False),
        sa.Column("profile_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_digest", sa.CHAR(64), nullable=False),
        sa.Column("source_identity_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_resource_id", sa.Uuid(), nullable=False),
        sa.Column("source_resource_version", sa.BigInteger(), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("definition_digest", sa.CHAR(64), nullable=False),
        sa.Column("approved_policy_version", sa.BigInteger(), nullable=False),
        sa.Column("approved_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "grant_id", "verification_ref"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "source_check_ref", name="access_source_check"
        ),
        sa.ForeignKeyConstraint(
            [
                "environment_id",
                "organization_id",
                "grant_id",
                "request_version",
                "profile_ref",
                "scope_ref",
            ],
            [
                "tooling.access_grant_verification_request.environment_id",
                "tooling.access_grant_verification_request.organization_id",
                "tooling.access_grant_verification_request.grant_id",
                "tooling.access_grant_verification_request.request_version",
                "tooling.access_grant_verification_request.profile_ref",
                "tooling.access_grant_verification_request.scope_ref",
            ],
            name="access_verification_request_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "request_version>0 AND profile_version>0 AND source_resource_version>0 "
            "AND approved_policy_version>0 AND length(btrim(source_kind))>0 "
            "AND profile_digest ~ '^[a-f0-9]{64}$' AND definition_digest ~ '^[a-f0-9]{64}$' "
            "AND verified_at<expires_at AND expires_at<=approved_expires_at",
            name="access_verification_valid",
        ),
        schema="tooling",
    )
    op.create_table(
        "access_grant_event",
        *scope_columns(),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "version", "event_id"],
            [
                "tooling.access_grant_revision.environment_id",
                "tooling.access_grant_revision.organization_id",
                "tooling.access_grant_revision.grant_id",
                "tooling.access_grant_revision.version",
                "tooling.access_grant_revision.event_id",
            ],
            name="access_event_revision_fk",
        ),
        scope_check(),
        sa.CheckConstraint(
            "version>0 AND length(btrim(event_type))>0 AND length(btrim(schema_version))>0 "
            "AND jsonb_typeof(payload)='object'",
            name="access_event_valid",
        ),
        schema="tooling",
    )
    op.execute("""
        CREATE FUNCTION tooling.guard_access_grant_record() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF TG_OP='INSERT' THEN
            IF NEW.version<>1 OR NEW.status<>'Draft' OR NEW.effective
                OR NEW.enforcement_state<>'DISABLED' OR NEW.verification_state<>'NOT_RUN' THEN
              RAISE EXCEPTION '访问授权初始状态无效' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
          END IF;
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION '访问授权记录不能删除' USING ERRCODE='23514';
          END IF;
          IF OLD.status IN ('Rejected','Revoked','Expired','Superseded') THEN
            RAISE EXCEPTION '终态访问授权不能修改' USING ERRCODE='23514';
          END IF;
          IF (NEW.environment_id,NEW.organization_id,NEW.grant_id,NEW.resource_kind,
              NEW.resource_id,NEW.api_resource_id,NEW.tool_resource_id,NEW.resource_revision,
              NEW.consumer_kind,NEW.consumer_id,NEW.created_by,NEW.created_at,
              NEW.payload->'definition',NEW.payload->'request_ref')
             IS DISTINCT FROM
             (OLD.environment_id,OLD.organization_id,OLD.grant_id,OLD.resource_kind,
              OLD.resource_id,OLD.api_resource_id,OLD.tool_resource_id,OLD.resource_revision,
              OLD.consumer_kind,OLD.consumer_id,OLD.created_by,OLD.created_at,
              OLD.payload->'definition',OLD.payload->'request_ref')
             OR NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at THEN
            RAISE EXCEPTION '访问授权原始依据或版本无效' USING ERRCODE='23514';
          END IF;
          IF NEW.status<>OLD.status AND NOT (
            (OLD.status='Draft' AND NEW.status IN ('Pending','Revoked')) OR
            (OLD.status='Pending' AND NEW.status IN ('Approved','Rejected','Revoked','Expired')) OR
            (OLD.status='Approved' AND NEW.status IN ('Revoked','Expired','Superseded'))
          ) THEN
            RAISE EXCEPTION '访问授权状态变更无效' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_grant_record_guard BEFORE INSERT OR UPDATE OR DELETE
        ON tooling.access_grant_record FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_grant_record()
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_grant_revision() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_record r
            WHERE r.environment_id=NEW.environment_id AND r.organization_id=NEW.organization_id
              AND r.grant_id=NEW.grant_id AND r.version=NEW.version AND r.payload=NEW.payload
          ) OR NEW.version<>(COALESCE((SELECT max(v.version) FROM tooling.access_grant_revision v
            WHERE v.environment_id=NEW.environment_id AND v.organization_id=NEW.organization_id
              AND v.grant_id=NEW.grant_id),0)+1) THEN
            RAISE EXCEPTION '访问授权版本与当前记录不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_grant_revision_insert BEFORE INSERT
        ON tooling.access_grant_revision FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_grant_revision()
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_grant_event() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        DECLARE source jsonb;
        BEGIN
          SELECT v.payload INTO source FROM tooling.access_grant_revision v
            WHERE v.environment_id=NEW.environment_id AND v.organization_id=NEW.organization_id
              AND v.grant_id=NEW.grant_id AND v.version=NEW.version AND v.event_id=NEW.event_id;
          IF source IS NULL OR NOT (NEW.payload ?& ARRAY[
              'grant_id','version','resource_kind','resource_id','resource_revision',
              'consumer_kind','consumer_id','scope_ref','policy_version','status',
              'verification_ref','occurred_at'
            ]) OR NEW.payload-ARRAY[
              'grant_id','version','resource_kind','resource_id','resource_revision',
              'consumer_kind','consumer_id','scope_ref','policy_version','status',
              'verification_ref','occurred_at'
            ]<>'{}'::jsonb OR
            NEW.payload->>'grant_id' IS DISTINCT FROM NEW.grant_id::text OR
            NEW.payload->>'version' IS DISTINCT FROM NEW.version::text OR
            NEW.payload->'resource_kind' IS DISTINCT FROM source#>'{definition,resource_kind}' OR
            NEW.payload->'resource_id' IS DISTINCT FROM source#>'{definition,resource_id}' OR
            NEW.payload->'resource_revision' IS DISTINCT FROM
              source#>'{definition,resource_revision}' OR
            NEW.payload->'consumer_kind' IS DISTINCT FROM source#>'{definition,consumer,kind}' OR
            NEW.payload->'consumer_id' IS DISTINCT FROM
              source#>'{definition,consumer,consumer_id}' OR
            NEW.payload->'scope_ref' IS DISTINCT FROM source#>'{definition,scope_ref}' OR
            NEW.payload->'policy_version' IS DISTINCT FROM source->'policy_version' OR
            NEW.payload->'status' IS DISTINCT FROM source->'status' OR
            NEW.payload->'verification_ref' IS DISTINCT FROM source->'verification_ref' OR
            (NEW.payload->>'occurred_at')::timestamptz IS DISTINCT FROM NEW.created_at THEN
            RAISE EXCEPTION '访问授权事件载荷不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_grant_event_insert BEFORE INSERT
        ON tooling.access_grant_event FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_grant_event()
    """)
    op.execute("""
        CREATE FUNCTION tooling.require_access_grant_evidence() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_event e JOIN runtime.outbox o
              ON o.event_id=e.event_id AND o.environment_id=e.environment_id::uuid
              AND o.organization_id=e.organization_id::uuid AND o.aggregate_id=e.grant_id
              AND o.aggregate_version=e.version AND o.event_type=e.event_type
              AND o.schema_version=e.schema_version AND o.payload_ref=e.event_id
            WHERE e.environment_id=NEW.environment_id AND e.organization_id=NEW.organization_id
              AND e.grant_id=NEW.grant_id AND e.version=NEW.version AND e.event_id=NEW.event_id
          ) THEN
            RAISE EXCEPTION '访问授权版本缺少事件或发件记录' USING ERRCODE='23514';
          END IF;
          RETURN NULL;
        END;
        $$
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER access_grant_revision_evidence AFTER INSERT
        ON tooling.access_grant_revision DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION tooling.require_access_grant_evidence()
    """)
    op.execute("""
        CREATE FUNCTION tooling.require_access_grant_revision() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_revision v
            WHERE v.environment_id=NEW.environment_id AND v.organization_id=NEW.organization_id
              AND v.grant_id=NEW.grant_id AND v.version=NEW.version AND v.payload=NEW.payload
          ) THEN
            RAISE EXCEPTION '访问授权记录缺少版本' USING ERRCODE='23514';
          END IF;
          RETURN NULL;
        END;
        $$
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER access_grant_record_revision AFTER INSERT OR UPDATE
        ON tooling.access_grant_record DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION tooling.require_access_grant_revision()
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_grant_receipt() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_record r
            WHERE r.environment_id=NEW.environment_id AND r.organization_id=NEW.organization_id
              AND r.grant_id=NEW.grant_id AND r.payload->>'policy_version'=NEW.policy_version::text
              AND ((NEW.operation='ENABLE' AND r.status='Approved'
                    AND r.enforcement_state='ENABLED')
                OR (NEW.operation='DISABLE' AND r.status='Approved'
                    AND r.enforcement_state='DISABLED')
                OR (NEW.operation='REVOKE' AND r.status='Revoked'
                    AND r.enforcement_state='DISABLED'))
          ) THEN
            RAISE EXCEPTION '消费者回执与当前授权状态不一致' USING ERRCODE='23514';
          END IF;
          IF NEW.receipt_version=1 THEN
            IF NEW.supersedes_receipt_id IS NOT NULL THEN
              RAISE EXCEPTION '首个回执不能包含前序记录' USING ERRCODE='23514';
            END IF;
          ELSIF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_consumer_receipt p
            WHERE p.environment_id=NEW.environment_id AND p.organization_id=NEW.organization_id
              AND p.grant_id=NEW.grant_id AND p.policy_version=NEW.policy_version
              AND p.consumer_kind=NEW.consumer_kind AND p.consumer_id=NEW.consumer_id
              AND p.receipt_version=NEW.receipt_version-1 AND p.receipt_id=NEW.supersedes_receipt_id
          ) THEN
            RAISE EXCEPTION '前序消费者回执不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_grant_receipt_insert BEFORE INSERT
        ON tooling.access_grant_consumer_receipt FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_grant_receipt()
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_verification_request() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_revision v
            WHERE v.environment_id=NEW.environment_id AND v.organization_id=NEW.organization_id
              AND v.grant_id=NEW.grant_id AND v.version=NEW.request_version
              AND v.payload->>'status'='Approved' AND v.payload->>'verification_state'='Pending'
              AND v.payload->>'approved_scope_ref'=NEW.scope_ref::text
          ) THEN
            RAISE EXCEPTION '核查任务与当前批准记录不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_verification_request_insert BEFORE INSERT
        ON tooling.access_grant_verification_request FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_verification_request()
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_verification_result() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_revision v
            WHERE v.environment_id=NEW.environment_id AND v.organization_id=NEW.organization_id
              AND v.grant_id=NEW.grant_id AND v.version=NEW.request_version
              AND v.payload#>>'{definition,resource_kind}'=NEW.source_kind
              AND v.payload#>>'{definition,resource_id}'=NEW.source_resource_id::text
              AND v.payload#>>'{definition,resource_revision}'=NEW.source_resource_version::text
              AND v.payload->>'approved_scope_ref'=NEW.scope_ref::text
              AND v.payload->>'policy_version'=NEW.approved_policy_version::text
              AND (v.payload->>'approved_expires_at')::timestamptz=NEW.approved_expires_at
          ) THEN
            RAISE EXCEPTION '核查结果与批准对象不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_verification_result_insert BEFORE INSERT
        ON tooling.access_grant_verification FOR EACH ROW
        EXECUTE FUNCTION tooling.guard_access_verification_result()
    """)
    tables = (
        "access_grant_record",
        "access_grant_revision",
        "access_grant_command",
        "access_grant_consumer_receipt",
        "access_grant_verification_request",
        "access_grant_verification",
        "access_grant_event",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
    )
    for table in tables:
        op.execute(f"ALTER TABLE tooling.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE tooling.{table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_scope ON tooling.{table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
        if table != "access_grant_record":
            op.execute(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON tooling.{table} "
                "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
            )


def downgrade() -> None:
    raise RuntimeError("访问授权及来源记录不允许自动降级")
