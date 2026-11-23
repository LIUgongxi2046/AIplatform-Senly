import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0106_rule_validation_queue"
down_revision = "0105_rule_validation_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rule_validation_request",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "operation_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "run_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.run_id",
             "runtime.job.step_id", "runtime.job.job_id"],
            name="rule_validation_job_scope",
        ),
        sa.CheckConstraint("revision > 0", name="rule_validation_revision_positive"),
        schema="ontology",
    )
    op.execute("""
        ALTER TABLE ontology.rule_validation_request ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ontology.rule_validation_request FORCE ROW LEVEL SECURITY;
        CREATE POLICY rule_validation_scope ON ontology.rule_validation_request USING (
            environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid
        )
    """)
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_ontology') THEN
            GRANT SELECT, INSERT ON ontology.rule_validation_request TO senly_ontology;
            GRANT USAGE ON SCHEMA runtime, assets, identity TO senly_ontology;
            GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_ontology;
            GRANT UPDATE (asset_id) ON assets.revision TO senly_ontology;
            GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
                identity.resource_grant TO senly_ontology;
            GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token
                TO senly_ontology;
            GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
                expires_at, revoked_at) ON identity.session TO senly_ontology;
            GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
                organization_id, membership_id, position_id, purpose, policy_version, selected_at,
                expires_at) ON identity.session_scope TO senly_ontology;
            GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
                identity.lock_external_identity(uuid, text, text),
                identity.lock_session(uuid, text),
                identity.lock_token_revocation(uuid, text, text) TO senly_ontology;
            GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.step_attempt,
                runtime.wait, runtime.stream_head, runtime.resource_projection, runtime.result
                TO senly_ontology;
            GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head,
                runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
                runtime.result, runtime.checkpoint, runtime.outbox TO senly_ontology;
            GRANT UPDATE (status, version, finished_at) ON runtime.run TO senly_ontology;
            GRANT UPDATE (status, version) ON runtime.step TO senly_ontology;
            GRANT UPDATE (status, available_at) ON runtime.job TO senly_ontology;
            GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_ontology;
            GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection
                TO senly_ontology;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("规则验证请求及原运行关系不允许自动删除")
