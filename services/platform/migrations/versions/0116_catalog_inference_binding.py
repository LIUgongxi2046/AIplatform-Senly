from alembic import op

revision = "0116_catalog_inference_binding"
down_revision = "0115_catalog_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT USAGE ON SCHEMA model_gateway TO senly_fr11_catalog;
                GRANT SELECT (environment_id, organization_id, model_id, revision)
                    ON model_gateway.model_revision TO senly_fr11_catalog;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                REVOKE SELECT (environment_id, organization_id, model_id, revision)
                    ON model_gateway.model_revision FROM senly_fr11_catalog;
                REVOKE USAGE ON SCHEMA model_gateway FROM senly_fr11_catalog;
            END IF;
        END $$
    """)
