import sqlalchemy as sa
from alembic import op

revision = "0084_model_verify_execution"
down_revision = "0083_tooling_resource_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_execution",
        *(
            sa.Column(name, sa.Uuid(), nullable=False)
            for name in (
                "environment_id",
                "organization_id",
                "verification_id",
                "run_id",
                "step_id",
                "job_id",
                "model_id",
                "manifest_id",
                "profile_ref",
                "input_ref",
                "scope_ref",
                "budget_scope_id",
                "initiator_id",
            )
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_version", sa.BigInteger(), nullable=False),
        sa.Column("input_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_digest", sa.CHAR(64), nullable=False),
        sa.Column("input_digest", sa.CHAR(64), nullable=False),
        sa.Column("node_key", sa.String(128), nullable=False),
        sa.Column("capability", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "verification_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "step_id",
            name="verification_execution_run_step",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision"],
            [
                "model_gateway.model_revision.environment_id",
                "model_gateway.model_revision.organization_id",
                "model_gateway.model_revision.model_id",
                "model_gateway.model_revision.revision",
            ],
            name="verification_execution_model_revision_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="verification_execution_run_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
            name="verification_execution_step_fk",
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
            name="verification_execution_job_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "budget_scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
            name="verification_execution_budget_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "profile_ref"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
            name="verification_execution_profile_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "input_ref"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
            name="verification_execution_input_fk",
        ),
        sa.CheckConstraint(
            "revision>0 AND policy_version>0 AND profile_version>0 AND input_version>0 "
            "AND length(btrim(node_key))>0 AND length(btrim(capability))>0 "
            "AND request_hash ~ '^[a-f0-9]{64}$' AND profile_digest ~ '^[a-f0-9]{64}$' "
            "AND input_digest ~ '^[a-f0-9]{64}$'",
            name="verification_execution_valid",
        ),
        schema="model_gateway",
    )
    op.create_index(
        "verification_execution_run_lookup",
        "verification_execution",
        ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
        schema="model_gateway",
    )
    op.execute("ALTER TABLE model_gateway.verification_execution ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_gateway.verification_execution FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY verification_execution_scope ON model_gateway.verification_execution
        USING (
          environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND
          organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        ) WITH CHECK (
          environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND
          organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        )
    """)
    op.execute("""
        CREATE FUNCTION model_gateway.guard_verification_execution() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM runtime.run r JOIN runtime.step s
              ON s.environment_id=r.environment_id AND s.organization_id=r.organization_id
              AND s.run_id=r.run_id
            WHERE r.environment_id=NEW.environment_id AND r.organization_id=NEW.organization_id
              AND r.run_id=NEW.run_id AND r.manifest_id=NEW.manifest_id
              AND r.initiator_id=NEW.initiator_id AND s.step_id=NEW.step_id
              AND s.node_key=NEW.node_key
          ) THEN
            RAISE EXCEPTION '核查运行或步骤与固定依据不一致' USING ERRCODE='23514';
          END IF;
          PERFORM 1 FROM assets.revision p
            WHERE p.environment_id=NEW.environment_id AND p.organization_id=NEW.organization_id
              AND p.asset_revision_id=NEW.profile_ref AND p.kind='MODEL_VERIFICATION_PROFILE'
              AND p.status='Published' AND p.revision=NEW.profile_version
              AND p.checksum=NEW.profile_digest FOR SHARE;
          IF NOT FOUND THEN
            RAISE EXCEPTION '核查配置版本或摘要不一致' USING ERRCODE='23514';
          END IF;
          PERFORM 1 FROM assets.revision i
            WHERE i.environment_id=NEW.environment_id AND i.organization_id=NEW.organization_id
              AND i.asset_revision_id=NEW.input_ref AND i.kind='MODEL_VERIFICATION_INPUT'
              AND i.status='Published' AND i.revision=NEW.input_version
              AND i.checksum=NEW.input_digest FOR SHARE;
          IF NOT FOUND THEN
            RAISE EXCEPTION '核查输入版本或摘要不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER verification_execution_binding BEFORE INSERT
        ON model_gateway.verification_execution FOR EACH ROW
        EXECUTE FUNCTION model_gateway.guard_verification_execution()
    """)
    op.execute("""
        CREATE TRIGGER verification_execution_immutable BEFORE UPDATE OR DELETE
        ON model_gateway.verification_execution FOR EACH ROW
        EXECUTE FUNCTION metering.reject_mutation()
    """)


def downgrade() -> None:
    raise RuntimeError("模型核查运行记录不允许自动降级")
