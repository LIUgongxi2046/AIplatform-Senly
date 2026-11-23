import sqlalchemy as sa
from alembic import op

revision = "0100_action_receipt"
down_revision = "0099_action_intent"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "action_receipt",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("source_event_id", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("payload_ref", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "action_id", "source_event_id"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "action_id"],
            [
                "integration.action_intent.environment_id",
                "integration.action_intent.organization_id",
                "integration.action_intent.action_id",
            ],
            name="action_receipt_intent",
        ),
        schema="integration",
    )
    op.execute("ALTER TABLE integration.action_receipt ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE integration.action_receipt FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY action_receipt_scope ON integration.action_receipt USING ("
        "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
        "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid)"
    )
    op.execute(
        "DO $block$ BEGIN IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles "
        "WHERE rolname='senly_fr06_fulfillment') THEN "
        "GRANT SELECT, INSERT ON integration.action_receipt TO senly_fr06_fulfillment; "
        "END IF; END $block$"
    )


def downgrade() -> None:
    raise RuntimeError("动作回执及来源证据不允许自动删除")
