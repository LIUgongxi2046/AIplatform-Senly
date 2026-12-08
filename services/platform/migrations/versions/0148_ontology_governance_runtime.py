from alembic import op

revision = "0148_ontology_governance_runtime"
down_revision = "0147_plugin_mcp_gateway"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ontology.ontology_pack_import (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            import_id uuid NOT NULL,
            pack_id varchar(128) NOT NULL,
            package_version text NOT NULL,
            package_digest char(64) NOT NULL,
            source_mapping jsonb NOT NULL,
            definition_refs jsonb NOT NULL,
            imported_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, import_id),
            UNIQUE (environment_id, organization_id, pack_id, package_version)
        );
        ALTER TABLE ontology.ontology_pack_import ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ontology.ontology_pack_import FORCE ROW LEVEL SECURITY;
        CREATE POLICY scoped_rows ON ontology.ontology_pack_import USING (
            environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid
        );
        CREATE TABLE ontology.source_object (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            object_id uuid NOT NULL,
            object_type_id uuid NOT NULL,
            source_id uuid NOT NULL,
            source_version bigint NOT NULL CHECK (source_version > 0),
            store_scope_id uuid,
            legal_scope_id uuid,
            properties jsonb NOT NULL CHECK (jsonb_typeof(properties) = 'object'),
            valid_from timestamptz NOT NULL,
            valid_until timestamptz CHECK (valid_until > valid_from),
            PRIMARY KEY (environment_id, organization_id, object_id, source_version),
            FOREIGN KEY (environment_id, organization_id, object_type_id)
                REFERENCES ontology.strong_object_type (
                    environment_id, organization_id, object_type_id
                )
        );
        CREATE UNIQUE INDEX ontology_current_source_object ON ontology.source_object
            (environment_id, organization_id, object_id) WHERE valid_until IS NULL;
        CREATE INDEX ontology_source_object_type ON ontology.source_object
            (environment_id, organization_id, object_type_id, valid_from);
        CREATE TABLE ontology.source_link (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            source_object_id uuid NOT NULL,
            source_version bigint NOT NULL,
            link_type_id uuid NOT NULL,
            target_object_id uuid NOT NULL,
            target_version bigint NOT NULL,
            PRIMARY KEY (environment_id, organization_id, source_object_id, source_version,
                         link_type_id, target_object_id, target_version),
            FOREIGN KEY (environment_id, organization_id, source_object_id, source_version)
                REFERENCES ontology.source_object (
                    environment_id, organization_id, object_id, source_version
                ),
            FOREIGN KEY (environment_id, organization_id, target_object_id, target_version)
                REFERENCES ontology.source_object (
                    environment_id, organization_id, object_id, source_version
                ),
            FOREIGN KEY (environment_id, organization_id, link_type_id)
                REFERENCES ontology.strong_link_type (environment_id, organization_id, link_type_id)
        );
        ALTER TABLE ontology.source_object ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ontology.source_object FORCE ROW LEVEL SECURITY;
        ALTER TABLE ontology.source_link ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ontology.source_link FORCE ROW LEVEL SECURITY;
        CREATE POLICY scoped_rows ON ontology.source_object USING (
            environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid
        );
        CREATE POLICY scoped_rows ON ontology.source_link USING (
            environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid
        );
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'senly_data') THEN
                GRANT USAGE ON SCHEMA ontology TO senly_data;
                GRANT SELECT ON ontology.lineage_edge TO senly_data;
                GRANT UPDATE (revalidation_state) ON ontology.lineage_edge TO senly_data;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'senly_ontology') THEN
                GRANT SELECT, INSERT ON ontology.ontology_pack_import TO senly_ontology;
                GRANT SELECT, INSERT ON ontology.source_object, ontology.source_link
                    TO senly_ontology;
                GRANT UPDATE (valid_until) ON ontology.source_object TO senly_ontology;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'senly_c03_runtime') THEN
                GRANT USAGE ON SCHEMA ontology TO senly_c03_runtime;
                GRANT SELECT ON ontology.lineage_edge TO senly_c03_runtime;
                GRANT SELECT ON ontology.source_object, ontology.source_link,
                    ontology.security_marking, ontology.strong_object_type,
                    ontology.strong_link_type TO senly_c03_runtime;
                GRANT UPDATE (valid_until) ON ontology.source_object TO senly_c03_runtime;
                GRANT SELECT, INSERT, UPDATE ON ontology.action_proposal TO senly_c03_runtime;
                GRANT USAGE ON SCHEMA integration TO senly_c03_runtime;
                GRANT SELECT, INSERT ON integration.action_intent, integration.action_receipt
                    TO senly_c03_runtime;
                GRANT UPDATE (status, version) ON integration.action_intent TO senly_c03_runtime;
                GRANT SELECT ON ontology.action_type_definition, ontology.rule_definition
                    TO senly_c03_runtime;
                GRANT USAGE ON SCHEMA tooling, data TO senly_c03_runtime;
                GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id,
                    tool_version, status, mode) ON tooling.tool TO senly_c03_runtime;
                GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
                    ON tooling.tool_version TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.drop_table("source_link", schema="ontology")
    op.drop_table("source_object", schema="ontology")
    op.drop_table("ontology_pack_import", schema="ontology")
