from alembic import op

revision = "0110_published_skill_package"
down_revision = "0109_verification_worker_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION assets.read_published_skill_package(
            p_environment uuid, p_organization uuid, p_revision uuid, p_path text
        )
        RETURNS jsonb
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $function$
            WITH package AS (
                SELECT d.details->'files' AS files
                FROM assets.revision AS r
                JOIN assets.decision AS d USING
                    (environment_id, organization_id, asset_revision_id)
                WHERE r.environment_id = p_environment
                  AND r.organization_id = p_organization
                  AND r.asset_revision_id = p_revision
                  AND r.environment_id::text = current_setting('senly.environment_id', true)
                  AND r.organization_id::text = current_setting('senly.organization_id', true)
                  AND r.kind = 'SKILL' AND r.status = 'Published'
                  AND d.details->>'record' = 'ASSET_METADATA'
                ORDER BY d.created_at DESC, d.decision_id DESC
                LIMIT 1
            )
            SELECT CASE WHEN p_path IS NULL THEN (
                SELECT coalesce(jsonb_agg(file.value - 'content' ORDER BY file.ordinality), '[]')
                FROM jsonb_array_elements(package.files) WITH ORDINALITY AS file(value, ordinality)
            ) ELSE (
                SELECT file.value
                FROM jsonb_array_elements(package.files) AS file(value)
                WHERE file.value->>'path' = p_path
            ) END
            FROM package
        $function$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION assets.read_published_skill_package(uuid, uuid, uuid, text)
        FROM PUBLIC
    """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr07_gateway') THEN
                GRANT EXECUTE ON FUNCTION assets.read_published_skill_package(
                    uuid, uuid, uuid, text) TO senly_fr07_gateway;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr31_assets') THEN
                GRANT EXECUTE ON FUNCTION assets.read_published_skill_package(
                    uuid, uuid, uuid, text) TO senly_fr31_assets;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION assets.read_published_skill_package(uuid, uuid, uuid, text)")
