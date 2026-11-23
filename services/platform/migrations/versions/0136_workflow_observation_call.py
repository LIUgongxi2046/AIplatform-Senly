from alembic import op

revision = "0136_workflow_observation_call"
down_revision = "0135_catalog_cron_binding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "workflow_tool_observation_call_key", "workflow_tool_observation",
        ["environment_id", "organization_id", "call_id"], unique=True, schema="runtime",
    )


def downgrade() -> None:
    op.drop_index(
        "workflow_tool_observation_call_key", table_name="workflow_tool_observation",
        schema="runtime",
    )
