from alembic import op

revision = "0115_catalog_drafts"
down_revision = "0114_cron_schedule"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA catalog")
    for kind in ("project", "application"):
        parent = ""
        if kind == "application":
            parent = """
                project_id uuid NOT NULL,
                FOREIGN KEY (environment_id,organization_id,project_id)
                    REFERENCES catalog.project(environment_id,organization_id,project_id),
            """
        op.execute(f"""
            CREATE TABLE catalog.{kind} (
                environment_id uuid NOT NULL,
                organization_id uuid NOT NULL,
                {kind}_id uuid NOT NULL,
                version bigint NOT NULL CHECK (version > 0),
                created_at timestamptz NOT NULL,
                created_by uuid NOT NULL,
                {parent}
                PRIMARY KEY (environment_id,organization_id,{kind}_id)
            );
            CREATE TABLE catalog.{kind}_revision (
                environment_id uuid NOT NULL,
                organization_id uuid NOT NULL,
                {kind}_id uuid NOT NULL,
                revision bigint NOT NULL CHECK (revision > 0),
                name varchar(200) NOT NULL CHECK (name ~ '\\S'),
                owner_id uuid NOT NULL,
                definition jsonb NOT NULL CHECK (jsonb_typeof(definition)='object'),
                recorded_at timestamptz NOT NULL,
                recorded_by uuid NOT NULL,
                PRIMARY KEY (environment_id,organization_id,{kind}_id,revision),
                FOREIGN KEY (environment_id,organization_id,{kind}_id)
                    REFERENCES catalog.{kind}
            );
            ALTER TABLE catalog.{kind} ADD FOREIGN KEY
                (environment_id,organization_id,{kind}_id,version)
                REFERENCES catalog.{kind}_revision DEFERRABLE INITIALLY DEFERRED;
            CREATE TRIGGER {kind}_revision_immutable
                BEFORE UPDATE OR DELETE ON catalog.{kind}_revision
                FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
        """)
    op.execute("""
        CREATE INDEX application_project ON catalog.application
            (environment_id,organization_id,project_id,application_id);
        CREATE TABLE catalog.command (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            principal_id uuid NOT NULL,
            operation text NOT NULL,
            request_key varchar(128) NOT NULL,
            request_digest char(64) NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
            resource_id uuid NOT NULL,
            revision bigint NOT NULL CHECK (revision > 0),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (environment_id,organization_id,principal_id,operation,request_key)
        );
        CREATE TRIGGER catalog_command_immutable BEFORE UPDATE OR DELETE ON catalog.command
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
    """)
    for name in ("project", "project_revision", "application", "application_revision", "command"):
        op.execute(f"""
            ALTER TABLE catalog.{name} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE catalog.{name} FORCE ROW LEVEL SECURITY;
            CREATE POLICY catalog_scope ON catalog.{name} USING (
                environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
            );
        """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_fr11_catalog') THEN
                GRANT USAGE ON SCHEMA catalog TO senly_fr11_catalog;
                GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA catalog TO senly_fr11_catalog;
                GRANT UPDATE (version) ON catalog.project, catalog.application
                    TO senly_fr11_catalog;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("项目和应用的历史修订不能自动删除")
