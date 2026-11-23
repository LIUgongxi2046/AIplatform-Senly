from alembic import op

revision = "0104_ontology_action_drafts"
down_revision = "0103_data_source_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ontology.rule_definition ALTER COLUMN name TYPE varchar(2000)")
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_ontology') THEN
            GRANT USAGE ON SCHEMA tooling, data TO senly_ontology;
            GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id,
                          tool_version, status, mode) ON tooling.tool TO senly_ontology;
            GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
                ON tooling.tool_version TO senly_ontology;
            GRANT SELECT (environment_id, organization_id, resource_id, status, validation_state)
                ON data.source_connection TO senly_ontology;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("结构化动作候选及范围权限不允许自动降级")
