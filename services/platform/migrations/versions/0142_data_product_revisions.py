import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0142_data_product_revisions"
down_revision = "0141_acceptance_scope_ref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_revision",
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("source_snapshot", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "resource_id", "revision"),
        sa.CheckConstraint("revision > 0", name="data_product_positive_revision"),
        schema="data",
    )
    op.execute("ALTER TABLE data.product_revision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data.product_revision FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY scoped_product_revision ON data.product_revision "
        "USING (environment_id=current_setting('senly.environment_id',true) "
        "AND organization_id=current_setting('senly.organization_id',true)) "
        "WITH CHECK (environment_id=current_setting('senly.environment_id',true) "
        "AND organization_id=current_setting('senly.organization_id',true))"
    )
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_data') THEN "
        "GRANT SELECT, INSERT, UPDATE ON data.product_revision TO senly_data; END IF; END $$"
    )


def downgrade() -> None:
    raise RuntimeError("已登记的数据产品及来源版本需要保留")
