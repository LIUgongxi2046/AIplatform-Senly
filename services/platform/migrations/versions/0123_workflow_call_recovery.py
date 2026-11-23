from alembic import op
from sqlalchemy import text

revision = "0123_workflow_call_recovery"
down_revision = "0122_workflow_tool_observation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "model_call_sending_by_run", "model_call",
        ["environment_id", "organization_id", "run_id", "step_id"], schema="metering",
        postgresql_where=text("send_state='Sending'"),
    )


def downgrade() -> None:
    op.drop_index("model_call_sending_by_run", table_name="model_call", schema="metering")
