import sqlalchemy as sa
from alembic import op

revision = "0092_model_verification_review"
down_revision = "0091_access_decision_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "verification_review_original_identity",
        "verification",
        ["environment_id", "organization_id", "model_id", "revision", "verification_id", "run_id"],
        schema="model_gateway",
    )
    op.create_table(
        "verification_review",
        *(
            sa.Column(name, sa.Uuid(), nullable=False)
            for name in (
                "environment_id",
                "organization_id",
                "review_id",
                "model_id",
                "verification_id",
                "run_id",
                "actor_id",
            )
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model_version", sa.BigInteger(), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "review_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "verification_id",
            "model_version",
            name="verification_review_version_unique",
        ),
        sa.ForeignKeyConstraint(
            [
                "environment_id",
                "organization_id",
                "model_id",
                "revision",
                "verification_id",
                "run_id",
            ],
            [
                "model_gateway.verification.environment_id",
                "model_gateway.verification.organization_id",
                "model_gateway.verification.model_id",
                "model_gateway.verification.revision",
                "model_gateway.verification.verification_id",
                "model_gateway.verification.run_id",
            ],
            name="verification_review_original_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision"],
            [
                "model_gateway.model_revision.environment_id",
                "model_gateway.model_revision.organization_id",
                "model_gateway.model_revision.model_id",
                "model_gateway.model_revision.revision",
            ],
            name="verification_review_model_revision_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="verification_review_run_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "actor_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
            name="verification_review_actor_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "model_version"],
            [
                "model_gateway.directory_version.environment_id",
                "model_gateway.directory_version.organization_id",
                "model_gateway.directory_version.model_id",
                "model_gateway.directory_version.version",
            ],
            name="verification_review_directory_version_fk",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.CheckConstraint(
            "revision>0 AND model_version>0 AND decision IN ('CONFIRM','RETURN','DEFER') "
            "AND (decision<>'CONFIRM' OR confirmed) AND length(btrim(reason))>0 "
            "AND request_hash ~ '^[a-f0-9]{64}$'",
            name="verification_review_valid",
        ),
        schema="model_gateway",
    )
    op.execute("ALTER TABLE model_gateway.verification_review ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_gateway.verification_review FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY verification_review_scope ON model_gateway.verification_review
        USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)
        WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)
    """)
    op.execute("""
        CREATE TRIGGER verification_review_immutable BEFORE UPDATE OR DELETE
        ON model_gateway.verification_review FOR EACH ROW
        EXECUTE FUNCTION metering.reject_mutation()
    """)


def downgrade() -> None:
    raise RuntimeError("模型验证人工复核记录不能自动降级")
