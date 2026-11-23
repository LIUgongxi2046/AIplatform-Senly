from alembic import op

revision = "0132_application_review"
down_revision = "0131_evaluation_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE catalog.application_review (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            revision bigint NOT NULL,
            review_id uuid NOT NULL,
            reviewer_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            evaluation_result_ref uuid NOT NULL,
            decision text NOT NULL CHECK (decision IN ('APPROVE','REJECT')),
            reason text NOT NULL CHECK (reason ~ '\\S' AND char_length(reason)<=2000),
            evidence_refs jsonb NOT NULL CHECK (jsonb_array_length(evidence_refs)>0),
            request_key varchar(128) NOT NULL CHECK (request_key ~ '\\S'),
            request_digest char(64) NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
            reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (environment_id,organization_id,application_id,revision),
            UNIQUE (environment_id,organization_id,review_id),
            UNIQUE (environment_id,organization_id,reviewer_id,request_key),
            FOREIGN KEY (environment_id,organization_id,application_id,revision)
                REFERENCES catalog.application_submission,
            FOREIGN KEY (environment_id,organization_id,evaluation_id)
                REFERENCES quality.evaluation_result,
            FOREIGN KEY (environment_id,organization_id,evaluation_result_ref)
                REFERENCES quality.evaluation_result(environment_id,organization_id,result_ref)
        );
        ALTER TABLE catalog.application_review ENABLE ROW LEVEL SECURITY;
        ALTER TABLE catalog.application_review FORCE ROW LEVEL SECURITY;
        CREATE POLICY application_review_scope ON catalog.application_review USING (
            environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
            AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        );
        CREATE TRIGGER application_review_immutable
            BEFORE UPDATE OR DELETE ON catalog.application_review
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();

        CREATE FUNCTION catalog.lock_application_review_candidate(
            app uuid, candidate_revision bigint, current_purpose text
        ) RETURNS TABLE (manifest_id uuid, submitted_by uuid, owner_id uuid, created_by uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $body$
            SELECT s.evaluation_manifest_id,s.submitted_by,r.owner_id,h.created_by
            FROM catalog.application h JOIN catalog.application_revision r
                USING(environment_id,organization_id,application_id)
            JOIN catalog.application_submission s
                USING(environment_id,organization_id,application_id,revision)
            WHERE h.environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
              AND h.organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
              AND h.application_id=app AND h.version=candidate_revision
              AND r.revision=candidate_revision AND r.definition->>'purpose'=current_purpose
            FOR UPDATE OF h
        $body$;
        REVOKE ALL ON FUNCTION catalog.lock_application_review_candidate(uuid,bigint,text)
            FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT,INSERT ON catalog.application_review TO senly_c03_runtime;
                GRANT EXECUTE ON FUNCTION
                    catalog.lock_application_review_candidate(uuid,bigint,text)
                    TO senly_c03_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT ON catalog.application_review TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("应用签核记录不能自动删除")
