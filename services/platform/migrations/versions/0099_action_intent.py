import sqlalchemy as sa
from alembic import op

revision = "0099_action_intent"
down_revision = "0098_access_grant_change_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA integration")
    op.create_table(
        "action_intent",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("business_key", sa.String(256), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("definition_version", sa.Uuid(), nullable=False),
        sa.Column("parameter_hash", sa.CHAR(64), nullable=False),
        sa.Column("approval_ref", sa.Uuid()),
        sa.Column("source_request_id", sa.String(256)),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "action_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "source_system_id",
            "business_key",
            name="action_business_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
            name="action_step_run",
        ),
        sa.CheckConstraint("parameter_hash ~ '^[a-f0-9]{64}$'", name="action_parameter_hash"),
        sa.CheckConstraint("version > 0", name="action_version_positive"),
        sa.CheckConstraint(
            "status IN ('Prepared','Dispatching','Accepted','Verified','Rejected','Unknown',"
            "'NotExecuted')",
            name="action_status",
        ),
        schema="integration",
    )
    op.create_index(
        "action_intent_run",
        "action_intent",
        ["environment_id", "organization_id", "run_id"],
        schema="integration",
    )
    op.execute("ALTER TABLE integration.action_intent ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE integration.action_intent FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY action_intent_scope ON integration.action_intent USING ("
        "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
        "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid)"
    )
    op.execute(
        "DO $block$ BEGIN IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles "
        "WHERE rolname='senly_fr06_fulfillment') THEN "
        "GRANT USAGE ON SCHEMA integration TO senly_fr06_fulfillment; "
        "GRANT SELECT, INSERT ON integration.action_intent TO senly_fr06_fulfillment; "
        "GRANT UPDATE(status,version) ON integration.action_intent TO senly_fr06_fulfillment; "
        "END IF; END $block$"
    )


def downgrade() -> None:
    raise RuntimeError("动作意图及原审批关联不允许自动删除")
