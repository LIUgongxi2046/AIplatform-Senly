import sqlalchemy as sa
from alembic import op

revision = "0103_data_source_identity"
down_revision = "0102_ontology_rule_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "source_connection",
        sa.Column(
            "resource_id", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
        schema="data",
    )
    op.create_unique_constraint(
        "source_resource_identity",
        "source_connection",
        ["environment_id", "organization_id", "resource_id"],
        schema="data",
    )
    op.execute("""
        CREATE TRIGGER source_identity_guard BEFORE UPDATE ON data.source_connection
        FOR EACH ROW EXECUTE FUNCTION tooling.guard_resource_identity('source_id')
    """)


def downgrade() -> None:
    raise RuntimeError("来源资源编号及引用不允许自动删除")
