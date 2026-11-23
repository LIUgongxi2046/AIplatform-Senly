from alembic import op

revision = "0126_workflow_package_copy"
down_revision = "0125_workflow_package_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION assets.create_initial_application_workflow(
            app uuid, actor uuid, graph jsonb, digest text, content_key uuid, revision_key uuid
        ) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
        DECLARE
            env uuid := NULLIF(current_setting('senly.environment_id',true),'')::uuid;
            org uuid := NULLIF(current_setting('senly.organization_id',true),'')::uuid;
            bound_project uuid;
            recorded timestamptz := clock_timestamp();
        BEGIN
            SELECT a.project_id INTO STRICT bound_project
            FROM catalog.application a
            WHERE a.environment_id=env AND a.organization_id=org AND a.application_id=app
              AND a.created_by=actor AND a.version=1
              AND NOT EXISTS (
                  SELECT 1 FROM catalog.application_revision d
                  WHERE d.environment_id=env AND d.organization_id=org AND d.application_id=app
              )
            FOR UPDATE OF a;
            PERFORM pg_advisory_xact_lock(hashtextextended(env||'|'||org||'|'||app,0));
            IF EXISTS (
                SELECT 1 FROM assets.revision
                WHERE environment_id=env AND organization_id=org AND asset_id=app
            ) THEN
                RETURN NULL;
            END IF;
            INSERT INTO assets.content(
                environment_id,organization_id,content_id,kind,schema_version,schema_ref,
                content,checksum,created_at,created_by
            ) VALUES (
                env,org,content_key,'WORKFLOW','1.0.0',
                'urn:senly:lld:catalog:1.0.0#/$defs/WorkflowGraph',graph,digest,recorded,actor
            );
            INSERT INTO assets.revision(
                environment_id,organization_id,asset_revision_id,asset_id,revision,project_id,
                kind,schema_version,content_ref,checksum,status,review_state,version,
                created_at,created_by,updated_at
            ) VALUES (
                env,org,revision_key,app,1,bound_project,'WORKFLOW',
                '1.0.0',content_key,digest,'Draft','Draft',1,recorded,actor,recorded
            );
            RETURN revision_key;
        END
        $body$;
        REVOKE ALL ON FUNCTION assets.create_initial_application_workflow(
            uuid,uuid,jsonb,text,uuid,uuid
        ) FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT EXECUTE ON FUNCTION assets.create_initial_application_workflow(
                    uuid,uuid,jsonb,text,uuid,uuid
                ) TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION assets.create_initial_application_workflow(uuid,uuid,jsonb,text,uuid,uuid)"
    )
