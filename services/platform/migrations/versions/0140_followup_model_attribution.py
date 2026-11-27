import sqlalchemy as sa
from alembic import op

revision = "0140_followup_model_attribution"
down_revision = "0139_readiness_and_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("task", sa.Column("model_run_id", sa.String(36)), schema="followup")
    op.add_column("task", sa.Column("model_call_id", sa.String(36)), schema="followup")
    op.create_check_constraint(
        "ck_followup_draft_model_attribution",
        "task",
        "(model_run_id IS NULL) = (model_call_id IS NULL)",
        schema="followup",
    )


def downgrade() -> None:
    raise RuntimeError("随访草稿的模型调用归属需要保留")
