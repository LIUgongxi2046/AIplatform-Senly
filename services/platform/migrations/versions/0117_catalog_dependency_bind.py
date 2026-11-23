from alembic import op

revision = "0117_catalog_dependency_bind"
down_revision = "0116_catalog_inference_binding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT USAGE ON SCHEMA assets, knowledge, tooling TO senly_fr11_catalog;
                GRANT SELECT (environment_id, organization_id, asset_id, revision, kind, status)
                    ON assets.revision TO senly_fr11_catalog;
                GRANT SELECT (environment_id, organization_id, doc_id, scope, owner_id, status,
                    classification, valid_from, valid_until, current_revision, published_revision)
                    ON knowledge.document TO senly_fr11_catalog;
                GRANT SELECT (environment_id, organization_id, doc_id, revision)
                    ON knowledge.document_revision TO senly_fr11_catalog;
                GRANT SELECT (environment_id, organization_id, resource_id, revision, mode, status,
                    credential_ref) ON tooling.tool TO senly_fr11_catalog;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                REVOKE SELECT (environment_id, organization_id, asset_id, revision, kind, status)
                    ON assets.revision FROM senly_fr11_catalog;
                REVOKE SELECT (environment_id, organization_id, doc_id, scope, owner_id, status,
                    classification, valid_from, valid_until, current_revision, published_revision)
                    ON knowledge.document FROM senly_fr11_catalog;
                REVOKE SELECT (environment_id, organization_id, doc_id, revision)
                    ON knowledge.document_revision FROM senly_fr11_catalog;
                REVOKE SELECT (environment_id, organization_id, resource_id, revision, mode, status,
                    credential_ref) ON tooling.tool FROM senly_fr11_catalog;
                REVOKE USAGE ON SCHEMA assets, knowledge, tooling FROM senly_fr11_catalog;
            END IF;
        END $$
    """)
