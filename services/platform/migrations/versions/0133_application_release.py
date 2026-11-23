from alembic import op

revision = "0133_application_release"
down_revision = "0132_application_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE catalog.release_manifest (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            manifest_id uuid NOT NULL,
            revision bigint NOT NULL,
            dependency_versions jsonb NOT NULL CHECK (jsonb_array_length(dependency_versions)>0),
            dependency_digest char(64) NOT NULL CHECK (dependency_digest ~ '^[a-f0-9]{64}$'),
            approved_evaluation_id uuid NOT NULL,
            review_ref uuid NOT NULL,
            definition jsonb NOT NULL CHECK (jsonb_typeof(definition)='object'),
            evaluation_dependencies jsonb NOT NULL
                CHECK (jsonb_typeof(evaluation_dependencies)='object'),
            checksum char(64) NOT NULL CHECK (checksum ~ '^[a-f0-9]{64}$'),
            published_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            published_by uuid NOT NULL,
            reason text NOT NULL CHECK (reason ~ '\\S' AND char_length(reason)<=2000),
            request_key varchar(128) NOT NULL CHECK (request_key ~ '\\S'),
            request_digest char(64) NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
            PRIMARY KEY (environment_id,organization_id,application_id,manifest_id),
            UNIQUE (environment_id,organization_id,manifest_id),
            UNIQUE (environment_id,organization_id,application_id,revision),
            UNIQUE (environment_id,organization_id,published_by,request_key),
            FOREIGN KEY (environment_id,organization_id,application_id,revision)
                REFERENCES catalog.application_review,
            FOREIGN KEY (environment_id,organization_id,review_ref)
                REFERENCES catalog.application_review(environment_id,organization_id,review_id),
            FOREIGN KEY (environment_id,organization_id,approved_evaluation_id)
                REFERENCES quality.evaluation_result
        );
        CREATE TABLE catalog.release_pointer (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            manifest_id uuid NOT NULL,
            version bigint NOT NULL CHECK (version>0),
            status text NOT NULL CHECK (status IN ('ACTIVE','DISABLED')),
            effective_at timestamptz NOT NULL,
            PRIMARY KEY (environment_id,organization_id,application_id,version),
            FOREIGN KEY (environment_id,organization_id,application_id,manifest_id)
                REFERENCES catalog.release_manifest
        );
    """)
    for name in ("release_manifest", "release_pointer"):
        op.execute(f"""
            ALTER TABLE catalog.{name} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE catalog.{name} FORCE ROW LEVEL SECURITY;
            CREATE POLICY release_scope ON catalog.{name} USING (
                environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
            );
            CREATE TRIGGER release_immutable BEFORE UPDATE OR DELETE ON catalog.{name}
                FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
        """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT,INSERT ON catalog.release_manifest,catalog.release_pointer
                    TO senly_c03_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT ON catalog.release_manifest,catalog.release_pointer
                    TO senly_fr11_catalog;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("应用发布记录不能自动删除")
