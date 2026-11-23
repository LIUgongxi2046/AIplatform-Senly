from alembic import op

revision = "0105_rule_validation_profile"
down_revision = "0104_ontology_action_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr31_assets') THEN
            GRANT USAGE ON SCHEMA ontology TO senly_fr31_assets;
            GRANT SELECT (environment_id, organization_id, rule_id, version, status, definition)
                ON ontology.rule_definition TO senly_fr31_assets;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("规则验证配置与原定义的范围权限不允许自动降级")
