from alembic import op

revision = "0131_evaluation_workflow"
down_revision = "0130_evaluation_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION catalog.read_evaluation_workflow(candidate uuid, current_purpose text)
        RETURNS TABLE (asset_revision_id uuid, asset_revision bigint, checksum text,
                       content_ref uuid, owned boolean, status text, graph jsonb)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
            SELECT w.asset_revision_id,w.revision,w.checksum,w.content_ref,
                   w.asset_id=a.application_id AND COALESCE(w.project_id=a.project_id,false),
                   w.status,assets.read_application_workflow(a.application_id,a.revision)
            FROM catalog.read_evaluation_candidate(candidate,current_purpose) a
            JOIN assets.revision w
              ON w.asset_revision_id=(a.definition->>'workflow_revision_ref')::uuid
            WHERE w.environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
              AND w.organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
              AND w.kind='WORKFLOW' AND w.schema_version='1.0.0'
        $body$;
        REVOKE ALL ON FUNCTION catalog.read_evaluation_workflow(uuid,text) FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT EXECUTE ON FUNCTION catalog.read_evaluation_workflow(uuid,text)
                    TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION catalog.read_evaluation_workflow(uuid,text)")
