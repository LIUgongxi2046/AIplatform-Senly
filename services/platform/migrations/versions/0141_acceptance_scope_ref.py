import sqlalchemy as sa
from alembic import op

revision = "0141_acceptance_scope_ref"
down_revision = "0140_followup_model_attribution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("acceptance", sa.Column("approved_scope_ref", sa.String(36)), schema="acceptance")


def downgrade() -> None:
    raise RuntimeError("运营采用引用的原验收范围需要保留")
