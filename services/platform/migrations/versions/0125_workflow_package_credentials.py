from alembic import op

revision = "0125_workflow_package_refs"
down_revision = "0124_workflow_session_variables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION identity.workflow_package_reference(
            reference uuid, consumer uuid, usage_purpose text
        ) RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $body$
            SELECT (payload->'definition'->>'credential_ref')::uuid
            FROM identity.managed_resource
            WHERE environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
              AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
              AND resource_id=reference AND resource_kind='credential-references'
              AND payload->>'state'='Active'
              AND payload->'definition'->>'purpose'=usage_purpose
              AND (payload->'definition'->>'valid_from')::timestamptz<=statement_timestamp()
              AND (payload->'definition'->>'valid_until')::timestamptz>statement_timestamp()
              AND payload->'definition'->'consumer_ids' ? consumer::text
              AND EXISTS (
                  SELECT 1 FROM jsonb_array_elements(payload->'versions') AS version(value)
                  WHERE version.value->>'version_id'=payload->>'current_version_id'
                    AND version.value->>'state'='Active'
                    AND version.value->>'revoked_at' IS NULL
                    AND (version.value->>'valid_from')::timestamptz<=statement_timestamp()
                    AND (version.value->>'valid_until')::timestamptz>statement_timestamp()
              )
        $body$;
        REVOKE ALL ON FUNCTION identity.workflow_package_reference(uuid,uuid,text) FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT EXECUTE ON FUNCTION identity.workflow_package_reference(uuid,uuid,text)
                    TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION identity.workflow_package_reference(uuid,uuid,text)")
