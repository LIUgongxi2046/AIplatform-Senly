from alembic import op

revision = "0127_application_submission"
down_revision = "0126_workflow_package_copy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE catalog.application_submission (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            revision bigint NOT NULL,
            submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            submitted_by uuid NOT NULL,
            reason varchar(2000) NOT NULL CHECK (reason ~ '\\S'),
            configuration_checksum char(64) NOT NULL
                CHECK (configuration_checksum ~ '^[a-f0-9]{64}$'),
            dependency_versions jsonb NOT NULL CHECK (jsonb_typeof(dependency_versions)='array'),
            PRIMARY KEY (environment_id,organization_id,application_id,revision),
            FOREIGN KEY (environment_id,organization_id,application_id,revision)
                REFERENCES catalog.application_revision,
            FOREIGN KEY (environment_id,submitted_by)
                REFERENCES identity.principal(environment_id,principal_id)
        );
        ALTER TABLE catalog.application_submission ENABLE ROW LEVEL SECURITY;
        ALTER TABLE catalog.application_submission FORCE ROW LEVEL SECURITY;
        CREATE POLICY catalog_scope ON catalog.application_submission USING (
            environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
            AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        );
        CREATE TRIGGER application_submission_immutable
            BEFORE UPDATE OR DELETE ON catalog.application_submission
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT SELECT, INSERT ON catalog.application_submission TO senly_fr11_catalog;
            END IF;
        END $block$;
    """)


def downgrade() -> None:
    raise RuntimeError("应用提审记录不能自动删除")
