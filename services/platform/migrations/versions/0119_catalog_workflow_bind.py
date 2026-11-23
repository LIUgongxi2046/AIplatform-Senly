from alembic import op

revision = "0119_catalog_workflow_bind"
down_revision = "0118_catalog_schema_bind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE catalog.application_revision
            ADD COLUMN workflow_revision_ref uuid
                GENERATED ALWAYS AS ((definition->>'workflow_revision_ref')::uuid) STORED,
            ADD CONSTRAINT application_workflow_kind
                CHECK (workflow_revision_ref IS NULL
                   OR COALESCE(definition->>'kind', '') IN ('Workflow','Chatflow')),
            ADD CONSTRAINT application_workflow_revision FOREIGN KEY (
                environment_id,organization_id,workflow_revision_ref
            ) REFERENCES assets.revision(environment_id,organization_id,asset_revision_id);
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT (asset_revision_id, schema_version) ON assets.revision
                    TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE catalog.application_revision DROP COLUMN workflow_revision_ref;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                REVOKE SELECT (asset_revision_id, schema_version) ON assets.revision
                    FROM senly_fr11_catalog;
            END IF;
        END $$;
    """)
