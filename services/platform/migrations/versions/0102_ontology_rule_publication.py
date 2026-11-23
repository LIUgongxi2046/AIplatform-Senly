import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0102_ontology_rule_publication"
down_revision = "0101_action_receipt_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "command",
        sa.Column("request_basis", postgresql.JSONB(none_as_null=True)),
        schema="ontology",
    )
    op.create_index(
        "ontology_rule_publication_revision",
        "command",
        ["environment_id", "organization_id", "resource_id", "result_version"],
        unique=True,
        schema="ontology",
        postgresql_where=sa.text("operation = 'business_rule.publish'"),
    )
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_ontology') THEN
            REVOKE UPDATE ON ontology.command FROM senly_ontology;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("已发布的规则依据及原回执不允许自动删除")
