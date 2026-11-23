from alembic import op

revision = "0128_quality_asset_project_scope"
down_revision = "0127_application_submission"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION assets.quality_project_exists(project uuid, asset_purpose text)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $body$
            SELECT EXISTS (
                SELECT 1 FROM catalog.project p JOIN catalog.project_revision r
                  USING(environment_id,organization_id,project_id)
                WHERE p.environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                  AND p.organization_id=
                      NULLIF(current_setting('senly.organization_id',true),'')::uuid
                  AND p.project_id=project AND p.version=r.revision
                  AND r.definition->>'purpose'=asset_purpose
            )
        $body$;
        REVOKE ALL ON FUNCTION assets.quality_project_exists(uuid,text) FROM PUBLIC;
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_fr31_assets') THEN
                GRANT EXECUTE ON FUNCTION assets.quality_project_exists(uuid,text)
                    TO senly_fr31_assets;
            END IF;
        END $block$;
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION assets.quality_project_exists(uuid,text)")
