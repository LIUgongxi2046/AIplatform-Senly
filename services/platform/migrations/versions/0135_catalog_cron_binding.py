from alembic import op

revision = "0135_catalog_cron_binding"
down_revision = "0134_runtime_release_launch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.catalog_cron_binding (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            trigger_id uuid NOT NULL,
            trigger_revision text NOT NULL,
            document jsonb NOT NULL CHECK (jsonb_typeof(document)='object'),
            PRIMARY KEY (environment_id, organization_id, trigger_id, trigger_revision),
            FOREIGN KEY (environment_id, organization_id, trigger_id, trigger_revision)
                REFERENCES runtime.cron_schedule
        );
        ALTER TABLE runtime.catalog_cron_binding ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.catalog_cron_binding FORCE ROW LEVEL SECURITY;
        CREATE POLICY catalog_cron_binding_scope ON runtime.catalog_cron_binding USING (
            environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
            AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        );
        CREATE TRIGGER catalog_cron_binding_immutable BEFORE UPDATE OR DELETE
            ON runtime.catalog_cron_binding FOR EACH ROW
            EXECUTE FUNCTION metering.reject_mutation();
        REVOKE ALL ON runtime.catalog_cron_binding FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT,INSERT ON runtime.catalog_cron_binding TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE runtime.catalog_cron_binding")
