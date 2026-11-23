import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0087_model_verify_authority"
down_revision = "0086_context_policy_current"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_authority",
        *(
            sa.Column(name, sa.Uuid(), nullable=False)
            for name in (
                "environment_id",
                "organization_id",
                "verification_id",
                "run_id",
                "step_id",
                "job_id",
                "principal_id",
                "model_id",
                "profile_ref",
                "input_ref",
                "scope_ref",
                "budget_scope_id",
            )
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("scope_version", sa.BigInteger(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("session_scope_id", sa.Uuid()),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("authenticated_identity", JSONB(), nullable=False),
        sa.Column("execution_context", JSONB(), nullable=False),
        sa.Column("session_scope", JSONB(none_as_null=True)),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("authority_hash", sa.CHAR(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("statement_timestamp()"),
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "verification_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "step_id",
            "job_id",
            name="verification_authority_job_unique",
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
            name="verification_authority_job_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
            name="verification_authority_principal_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision"],
            [
                "model_gateway.model_revision.environment_id",
                "model_gateway.model_revision.organization_id",
                "model_gateway.model_revision.model_id",
                "model_gateway.model_revision.revision",
            ],
            name="verification_authority_model_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "profile_ref"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
            name="verification_authority_profile_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "input_ref"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
            name="verification_authority_input_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "budget_scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
            name="verification_authority_budget_fk",
        ),
        sa.CheckConstraint(
            "revision>0 AND scope_version>0 AND policy_version>0 AND schema_version='1.0.0' "
            "AND request_hash ~ '^[a-f0-9]{64}$' AND authority_hash ~ '^[a-f0-9]{64}$' "
            "AND length(btrim(purpose))>0",
            name="verification_authority_valid",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(authenticated_identity)='object' "
            "AND authenticated_identity ?& ARRAY['principal_id','issuer','subject','client_id',"
            "'transport','issued_at','expires_at','token_id','session_digest'] "
            "AND authenticated_identity->>'principal_id'=principal_id::text) IS TRUE",
            name="verification_authority_identity",
        ),
        sa.CheckConstraint(
            "(jsonb_typeof(execution_context)='object' "
            "AND execution_context->>'environment_id'=environment_id::text "
            "AND execution_context->>'organization_id'=organization_id::text "
            "AND execution_context->>'resource_id'=model_id::text "
            "AND execution_context->>'action'='model.verify' "
            "AND execution_context->>'initiator_id'=principal_id::text "
            "AND execution_context->>'purpose'=purpose "
            "AND execution_context->>'policy_version'=policy_version::text) IS TRUE",
            name="verification_authority_context",
        ),
        sa.CheckConstraint(
            "((authenticated_identity->>'transport'='BEARER' AND session_scope_id IS NULL "
            "AND session_scope IS NULL AND authenticated_identity->'session_digest'='null'::jsonb) "
            "OR (authenticated_identity->>'transport'='SESSION' AND session_scope_id IS NOT NULL "
            "AND jsonb_typeof(session_scope)='object' "
            "AND authenticated_identity->>'session_digest' IS NOT NULL "
            "AND authenticated_identity->'token_id'='null'::jsonb "
            "AND session_scope->>'scope_id'=session_scope_id::text "
            "AND session_scope->>'scope_version'=scope_version::text "
            "AND session_scope->>'policy_version'=policy_version::text "
            "AND session_scope->>'environment_id'=environment_id::text "
            "AND session_scope->>'organization_id'=organization_id::text "
            "AND session_scope->>'purpose'=purpose)) IS TRUE",
            name="verification_authority_session",
        ),
        schema="model_gateway",
    )
    op.execute("ALTER TABLE model_gateway.verification_authority ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_gateway.verification_authority FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY verification_authority_scope ON model_gateway.verification_authority
        USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)
        WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)
    """)
    op.execute("""
        CREATE TRIGGER verification_authority_immutable BEFORE UPDATE OR DELETE
        ON model_gateway.verification_authority FOR EACH ROW
        EXECUTE FUNCTION metering.reject_mutation()
    """)


def downgrade() -> None:
    raise RuntimeError("模型核查原身份与范围依据不能自动降级")
