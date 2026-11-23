from alembic import op

revision = "0118_catalog_schema_bind"
down_revision = "0117_catalog_dependency_bind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT (environment_id, organization_id, content_id, kind, schema_version)
                    ON assets.content TO senly_fr11_catalog;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                REVOKE SELECT (environment_id, organization_id, content_id, kind, schema_version)
                    ON assets.content FROM senly_fr11_catalog;
            END IF;
        END $$
    """)
