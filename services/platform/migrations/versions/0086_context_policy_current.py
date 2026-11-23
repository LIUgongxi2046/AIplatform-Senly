import sqlalchemy as sa
from alembic import op

revision = "0086_context_policy_current"
down_revision = "0085_access_grant_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "data_processing_policy_identity_version",
        "data_processing_policy",
        ["environment_id", "organization_id", "policy_id", "version"],
        schema="context",
    )
    op.execute("""
        CREATE TRIGGER data_processing_policy_immutable BEFORE UPDATE OR DELETE
        ON context.data_processing_policy FOR EACH ROW
        EXECUTE FUNCTION metering.reject_mutation()
    """)
    op.create_table(
        "data_processing_policy_current",
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("policy_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "policy_id", "version"],
            [
                "context.data_processing_policy.environment_id",
                "context.data_processing_policy.organization_id",
                "context.data_processing_policy.policy_id",
                "context.data_processing_policy.version",
            ],
            name="current_policy_history_fk",
        ),
        sa.CheckConstraint(
            "version>0 AND environment_id=environment_id::uuid::text "
            "AND organization_id=organization_id::uuid::text AND policy_id=policy_id::uuid::text",
            name="current_policy_valid",
        ),
        schema="context",
    )
    op.execute("ALTER TABLE context.data_processing_policy_current ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE context.data_processing_policy_current FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY data_processing_policy_current_scope
        ON context.data_processing_policy_current
        USING (
          environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND
          organization_id=NULLIF(current_setting('senly.organization_id',true),'')
        ) WITH CHECK (
          environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND
          organization_id=NULLIF(current_setting('senly.organization_id',true),'')
        )
    """)
    op.execute("""
        CREATE FUNCTION context.guard_data_processing_policy_current() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION '当前政策指针不能删除' USING ERRCODE='23514';
          END IF;
          IF (NEW.environment_id,NEW.organization_id) IS DISTINCT FROM
             (OLD.environment_id,OLD.organization_id) THEN
            RAISE EXCEPTION '当前政策范围不能修改' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER data_processing_policy_current_guard BEFORE UPDATE OR DELETE
        ON context.data_processing_policy_current FOR EACH ROW
        EXECUTE FUNCTION context.guard_data_processing_policy_current()
    """)
    op.execute("""
        CREATE FUNCTION context.lock_data_processing_policy(
          target_environment uuid, target_organization uuid, shared boolean
        ) RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        DECLARE lock_key bigint;
        BEGIN
          IF target_environment IS NULL OR target_organization IS NULL OR shared IS NULL OR
             target_environment::text IS DISTINCT FROM
               NULLIF(current_setting('senly.environment_id',true),'') OR
             target_organization::text IS DISTINCT FROM
               NULLIF(current_setting('senly.organization_id',true),'') THEN
            RAISE EXCEPTION '数据处理政策锁范围无效' USING ERRCODE='23514';
          END IF;
          lock_key := hashtextextended(
            'context.policy:' || target_environment::text || ':' || target_organization::text, 0
          );
          IF shared THEN
            PERFORM pg_advisory_xact_lock_shared(lock_key);
          ELSE
            PERFORM pg_advisory_xact_lock(lock_key);
          END IF;
        END;
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION context.lock_data_processing_policy(uuid,uuid,boolean) FROM PUBLIC"
    )


def downgrade() -> None:
    raise RuntimeError("数据处理政策与当前指针不允许自动降级")
