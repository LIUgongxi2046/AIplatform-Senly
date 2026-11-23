from alembic import op

revision = "0120_application_workflow_drafts"
down_revision = "0119_catalog_workflow_bind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION assets.append_application_workflow(
            app uuid, actor uuid, graph jsonb, digest text, content_key uuid, revision_key uuid
        ) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
        DECLARE
            env uuid := NULLIF(current_setting('senly.environment_id',true),'')::uuid;
            org uuid := NULLIF(current_setting('senly.organization_id',true),'')::uuid;
            bound_project uuid;
            next_revision bigint;
            recorded timestamptz := clock_timestamp();
        BEGIN
            SELECT a.project_id INTO STRICT bound_project
            FROM catalog.application a JOIN catalog.application_revision d
              USING(environment_id,organization_id,application_id)
            WHERE a.environment_id=env AND a.organization_id=org AND a.application_id=app
              AND a.version=d.revision AND d.definition->>'kind' IN ('Workflow','Chatflow')
            FOR UPDATE OF a;
            PERFORM pg_advisory_xact_lock(hashtextextended(env||'|'||org||'|'||app,0));
            IF EXISTS (
                SELECT 1 FROM assets.revision
                WHERE environment_id=env AND organization_id=org AND asset_id=app
                  AND (kind<>'WORKFLOW' OR project_id IS DISTINCT FROM bound_project)
            ) THEN
                RAISE EXCEPTION '当前应用标识已由其他资产使用' USING ERRCODE='23505';
            END IF;
            SELECT COALESCE(MAX(revision),0)+1 INTO next_revision FROM assets.revision
            WHERE environment_id=env AND organization_id=org AND asset_id=app;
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
                env,org,revision_key,app,next_revision,bound_project,'WORKFLOW',
                '1.0.0',content_key,digest,'Draft','Draft',1,recorded,actor,recorded
            );
            RETURN revision_key;
        END
        $body$;
        REVOKE ALL ON FUNCTION assets.append_application_workflow(
            uuid,uuid,jsonb,text,uuid,uuid
        ) FROM PUBLIC;

        CREATE FUNCTION assets.read_application_workflow(app uuid, app_revision bigint)
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp AS $body$
            SELECT c.content
            FROM catalog.application_revision a JOIN assets.revision r
              ON a.environment_id=r.environment_id AND a.organization_id=r.organization_id
                AND a.workflow_revision_ref=r.asset_revision_id
            JOIN assets.content c
              ON c.environment_id=r.environment_id AND c.organization_id=r.organization_id
            WHERE a.environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
              AND a.organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
              AND a.application_id=app AND a.revision=app_revision
              AND r.kind='WORKFLOW' AND r.schema_version='1.0.0'
              AND c.content_id=r.content_ref AND c.checksum=r.checksum
        $body$;
        REVOKE ALL ON FUNCTION assets.read_application_workflow(uuid,bigint) FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT (project_id,content_ref,checksum) ON assets.revision
                    TO senly_fr11_catalog;
                GRANT EXECUTE ON FUNCTION assets.append_application_workflow(
                    uuid,uuid,jsonb,text,uuid,uuid
                ), assets.read_application_workflow(uuid,bigint) TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        DROP FUNCTION assets.read_application_workflow(uuid,bigint);
        DROP FUNCTION assets.append_application_workflow(uuid,uuid,jsonb,text,uuid,uuid);
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                REVOKE SELECT (project_id,content_ref,checksum) ON assets.revision
                    FROM senly_fr11_catalog;
            END IF;
        END $$;
    """)
