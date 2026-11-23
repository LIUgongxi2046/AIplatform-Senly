from alembic import op

revision = "0111_skill_original_authority"
down_revision = "0110_published_skill_package"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION content.lock_skill_original(
            p_environment uuid, p_organization uuid, p_document uuid, p_version bigint,
            p_policy uuid, p_license uuid, p_retention uuid, p_purpose text,
            p_checksum text, p_media_type text, p_size bigint
        ) RETURNS TABLE (
            source_id uuid, source_version text, acl_version bigint,
            license_ref uuid, retention_policy_id uuid
        )
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
        AS $function$
            SELECT p.source_id, p.source_version::text, p.acl_version,
                   p.license_ref, p.retention_policy_id
            FROM knowledge.document_version AS d
            JOIN content.object_content AS o
              ON (o.environment_id, o.organization_id, o.object_id, o.checksum) =
                 (d.environment_id, d.organization_id, d.original_object_ref, d.checksum)
            JOIN content.promotion AS m
              ON (m.environment_id, m.organization_id, m.document_id, m.object_id, m.object_key) =
                 (d.environment_id, d.organization_id, d.doc_id, o.object_id, o.object_key)
            JOIN content.upload_session AS u
              ON (u.environment_id, u.organization_id, u.upload_id, u.document_id,
                  u.document_version) =
                 (m.environment_id, m.organization_id, m.upload_id, d.doc_id, d.doc_version)
            JOIN content.source_policy AS p
              ON (p.environment_id, p.organization_id, p.policy_id, p.version) =
                 (u.environment_id, u.organization_id, u.policy_id, u.policy_version)
            WHERE (d.environment_id, d.organization_id, d.doc_id, d.doc_version) =
                  (p_environment, p_organization, p_document, p_version)
              AND d.environment_id::text = current_setting('senly.environment_id', true)
              AND d.organization_id::text = current_setting('senly.organization_id', true)
              AND d.status IN ('Submitted', 'Approved', 'Indexing', 'Published')
              AND (d.valid_from IS NULL OR d.valid_from <= statement_timestamp())
              AND (d.valid_until IS NULL OR d.valid_until > statement_timestamp())
              AND m.status = 'Verified' AND u.status = 'Completed' AND u.purpose = p_purpose
              AND o.checksum = p_checksum AND o.media_type = p_media_type AND o.size_bytes = p_size
              AND (p.source_id, p.source_version, p.acl_version, p.license_ref,
                   p.retention_policy_id) =
                  (d.source_id, d.source_version, d.acl_version,
                   d.license_ref, d.retention_policy_id)
              AND p.policy_id = p_policy AND p.license_ref = p_license
              AND p.retention_policy_id = p_retention AND p.purpose = p_purpose
              AND p.revoked_at IS NULL AND p.valid_from <= statement_timestamp()
              AND p.valid_until > statement_timestamp()
              AND p.allowed_media_types ? p_media_type AND p_size <= p.max_bytes
              AND NOT EXISTS (
                  SELECT 1 FROM content.source_policy AS newer
                  WHERE (newer.environment_id, newer.organization_id, newer.policy_id) =
                        (p.environment_id, p.organization_id, p.policy_id)
                    AND newer.version > p.version
              )
            FOR SHARE OF d, p
        $function$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION content.lock_skill_original(
            uuid, uuid, uuid, bigint, uuid, uuid, uuid, text, text, text, bigint
        ) FROM PUBLIC
    """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr07_gateway') THEN
                GRANT EXECUTE ON FUNCTION content.lock_skill_original(
                    uuid, uuid, uuid, bigint, uuid, uuid, uuid, text, text, text, bigint
                ) TO senly_fr07_gateway;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr31_assets') THEN
                GRANT USAGE ON SCHEMA content TO senly_fr31_assets;
                GRANT EXECUTE ON FUNCTION content.lock_skill_original(
                    uuid, uuid, uuid, bigint, uuid, uuid, uuid, text, text, text, bigint
                ) TO senly_fr31_assets;
                GRANT SELECT ON content.source_current, content.source_license,
                    content.source_acl, content.retention_rule TO senly_fr31_assets;
                GRANT UPDATE (source_id) ON content.source_current, content.source_license,
                    content.source_acl TO senly_fr31_assets;
                GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_fr31_assets;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("Skill 原件授权不能自动降级")
