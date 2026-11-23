from alembic import op

revision = "0112_run_original_input"
down_revision = "0111_skill_original_authority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION content.lock_run_original(
            p_environment uuid, p_organization uuid, p_document uuid,
            p_policy uuid, p_retention uuid, p_purpose text
        ) RETURNS TABLE (
            resource_id uuid, resource_version bigint, object_id uuid, object_key text,
            media_type text, byte_length bigint, checksum text, source_id uuid,
            source_version text, acl_version bigint, license_ref uuid, retention_policy_id uuid
        )
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
        AS $function$
            SELECT d.doc_id, d.doc_version, o.object_id, o.object_key::text, o.media_type::text,
                   o.size_bytes, o.checksum::text, proof.source_id, proof.source_version,
                   proof.acl_version, proof.license_ref, proof.retention_policy_id
            FROM knowledge.document_version d
            JOIN content.object_content o
              ON (o.environment_id, o.organization_id, o.object_id, o.checksum) =
                 (d.environment_id, d.organization_id, d.original_object_ref, d.checksum)
            CROSS JOIN LATERAL content.lock_skill_original(
                p_environment, p_organization, p_document, d.doc_version,
                p_policy, d.license_ref, p_retention, p_purpose,
                o.checksum::text, o.media_type::text, o.size_bytes
            ) proof
            WHERE (d.environment_id, d.organization_id, d.doc_id) =
                  (p_environment, p_organization, p_document)
              AND d.environment_id::text = current_setting('senly.environment_id', true)
              AND d.organization_id::text = current_setting('senly.organization_id', true)
              AND NOT EXISTS (
                  SELECT 1 FROM knowledge.document_version newer
                  WHERE (newer.environment_id, newer.organization_id, newer.doc_id) =
                        (d.environment_id, d.organization_id, d.doc_id)
                    AND newer.doc_version > d.doc_version
              )
        $function$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION content.lock_run_original(uuid, uuid, uuid, uuid, uuid, text)
            FROM PUBLIC
    """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_c03_runtime') THEN
                GRANT USAGE ON SCHEMA content TO senly_c03_runtime;
                GRANT EXECUTE ON FUNCTION
                    content.lock_run_original(uuid, uuid, uuid, uuid, uuid, text)
                    TO senly_c03_runtime;
                GRANT SELECT ON content.source_current, content.source_license,
                    content.source_acl, content.retention_rule TO senly_c03_runtime;
                GRANT UPDATE (source_id) ON content.source_current, content.source_license,
                    content.source_acl TO senly_c03_runtime;
                GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_c03_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr07_gateway') THEN
                GRANT EXECUTE ON FUNCTION
                    content.lock_run_original(uuid, uuid, uuid, uuid, uuid, text)
                    TO senly_fr07_gateway;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("Run 原件准入授权不能自动降级")
