from alembic import op

revision = "0129_evaluation_run"
down_revision = "0128_quality_asset_project_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE catalog.application_submission
            ADD COLUMN evaluation_manifest_id uuid NOT NULL DEFAULT gen_random_uuid(),
            ADD UNIQUE (environment_id,organization_id,evaluation_manifest_id);
        CREATE FUNCTION catalog.read_evaluation_candidate(candidate uuid, current_purpose text)
        RETURNS TABLE (application_id uuid, project_id uuid, revision bigint,
                       configuration_checksum text, dependency_versions jsonb, definition jsonb)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
            SELECT s.application_id,a.project_id,s.revision,s.configuration_checksum::text,
                   s.dependency_versions,r.definition
            FROM catalog.application_submission s JOIN catalog.application a
              USING(environment_id,organization_id,application_id)
            JOIN catalog.application_revision r USING(environment_id,organization_id,
                                                      application_id,revision)
            WHERE s.environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
              AND s.organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
              AND s.evaluation_manifest_id=candidate
              AND r.definition->>'purpose'=current_purpose
        $body$;
        REVOKE ALL ON FUNCTION catalog.read_evaluation_candidate(uuid,text) FROM PUBLIC;
        CREATE SCHEMA quality;
        CREATE TABLE quality.evaluation (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            manifest_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step_id uuid NOT NULL,
            job_id uuid NOT NULL,
            initiator_id uuid NOT NULL,
            executor_id uuid NOT NULL,
            purpose varchar(128) NOT NULL,
            request_key varchar(128) NOT NULL CHECK (request_key ~ '\\S'),
            request_digest char(64) NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
            snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot)='object'),
            dependency_snapshot jsonb NOT NULL CHECK (jsonb_typeof(dependency_snapshot)='object'),
            fixed_samples jsonb NOT NULL CHECK (jsonb_array_length(fixed_samples)>0),
            PRIMARY KEY (environment_id,organization_id,evaluation_id),
            UNIQUE (environment_id,organization_id,initiator_id,request_key),
            UNIQUE (environment_id,organization_id,run_id),
            FOREIGN KEY (environment_id,organization_id,manifest_id)
                REFERENCES catalog.application_submission
                    (environment_id,organization_id,evaluation_manifest_id),
            FOREIGN KEY (environment_id,organization_id,run_id,step_id,job_id)
                REFERENCES runtime.job(environment_id,organization_id,run_id,step_id,job_id),
            CHECK (snapshot->>'original_denominator'=jsonb_array_length(fixed_samples)::text)
        );
        ALTER TABLE quality.evaluation ENABLE ROW LEVEL SECURITY;
        ALTER TABLE quality.evaluation FORCE ROW LEVEL SECURITY;
        CREATE POLICY evaluation_scope ON quality.evaluation USING (
            environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
            AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        );
        CREATE TRIGGER evaluation_immutable BEFORE UPDATE OR DELETE ON quality.evaluation
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT USAGE ON SCHEMA catalog,quality TO senly_c03_runtime;
                GRANT EXECUTE ON FUNCTION catalog.read_evaluation_candidate(uuid,text),
                    assets.quality_project_exists(uuid,text) TO senly_c03_runtime;
                GRANT SELECT,INSERT ON quality.evaluation TO senly_c03_runtime;
            END IF;
        END $block$;
    """)


def downgrade() -> None:
    raise RuntimeError("评估受理和原配置不能自动删除")
