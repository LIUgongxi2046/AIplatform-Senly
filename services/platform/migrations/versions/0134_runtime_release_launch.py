from alembic import op

revision = "0134_runtime_release_launch"
down_revision = "0133_application_release"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION catalog.lock_launch_release(
            app uuid, requested uuid, current_purpose text, replay boolean
        ) RETURNS TABLE (candidate_id uuid, project_id uuid, revision bigint, definition jsonb,
                         dependencies jsonb, dependency_digest text, checksum text,
                         evaluated_dependencies jsonb)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
        DECLARE
            env uuid := NULLIF(current_setting('senly.environment_id',true),'')::uuid;
            org uuid := NULLIF(current_setting('senly.organization_id',true),'')::uuid;
        BEGIN
            PERFORM 1 FROM catalog.application a WHERE
                a.environment_id=env AND a.organization_id=org AND a.application_id=app
                FOR UPDATE;
            IF NOT FOUND THEN RETURN; END IF;
            RETURN QUERY
                SELECT s.evaluation_manifest_id,a.project_id,m.revision,m.definition,
                       m.dependency_versions,m.dependency_digest::text,m.checksum::text,
                       m.evaluation_dependencies
                FROM catalog.release_manifest m
                JOIN catalog.application a USING(environment_id,organization_id,application_id)
                JOIN catalog.application_submission s
                    USING(environment_id,organization_id,application_id,revision)
                WHERE m.environment_id=env AND m.organization_id=org AND m.application_id=app
                  AND m.manifest_id=requested AND m.definition->>'purpose'=current_purpose
                  AND (replay OR requested=(
                    SELECT CASE WHEN p.status='ACTIVE' THEN p.manifest_id END
                    FROM catalog.release_pointer p
                    WHERE p.environment_id=env AND p.organization_id=org AND p.application_id=app
                      AND p.effective_at<=statement_timestamp()
                    ORDER BY p.version DESC LIMIT 1
                  ));
        END
        $body$;
        REVOKE ALL ON FUNCTION catalog.lock_launch_release(uuid,uuid,text,boolean) FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT EXECUTE ON FUNCTION catalog.lock_launch_release(uuid,uuid,text,boolean)
                    TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION catalog.lock_launch_release(uuid,uuid,text,boolean)")
