from alembic import op

revision = "0147_plugin_mcp_gateway"
down_revision = "0146_ontology_strong_typing"
branch_labels = None
depends_on = None

TABLES = (
    "plugin_package", "plugin_scan_issue", "credential_broker_binding", "plugin_installation",
    "mcp_drift_record", "emergency_disable_receipt",
)


def upgrade() -> None:
    op.execute("CREATE SCHEMA plugins")
    op.execute("""
        CREATE TABLE plugins.plugin_package (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            plugin_id uuid NOT NULL,
            plugin_code varchar(128) NOT NULL,
            category varchar(32) NOT NULL CHECK (
                category IN ('StarterPack', 'OrgPrivate', 'PendingReview')
            ),
            name varchar(200) NOT NULL,
            plugin_version varchar(64) NOT NULL,
            status varchar(24) NOT NULL CHECK (status IN (
                'Draft', 'Scanning', 'ScanFailed', 'ReviewPending', 'Published', 'Revoked'
            )),
            visibility_scope varchar(24) NOT NULL CHECK (
                visibility_scope IN ('PLATFORM_ALL', 'ORG_ONLY', 'ROLE_SCOPED')
            ),
            manifest_json jsonb NOT NULL,
            asset_revision_id uuid,
            rfc8785_digest char(64) NOT NULL,
            signature text NOT NULL,
            submitted_by uuid NOT NULL,
            reviewed_by uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, plugin_id),
            UNIQUE (environment_id, organization_id, plugin_code, plugin_version),
            CHECK (reviewed_by IS NULL OR reviewed_by <> submitted_by),
            FOREIGN KEY (environment_id, organization_id, asset_revision_id)
                REFERENCES assets.revision (environment_id, organization_id, asset_revision_id)
        )
    """)
    op.execute("""
        CREATE TABLE plugins.plugin_scan_issue (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            issue_id uuid NOT NULL,
            plugin_id uuid NOT NULL,
            rule_code varchar(64) NOT NULL CHECK (rule_code IN (
                'SCHEMA_STRICT_OBJECT', 'TOOL_DESC_INJECTION', 'FORBIDDEN_SHELL_SQL_HTTP',
                'ALLOWLIST_VIOLATION', 'ENTRYPOINT_SKILL_MD'
            )),
            severity varchar(16) NOT NULL CHECK (severity IN ('BLOCKING', 'PASS')),
            target_path varchar(256) NOT NULL,
            detail text NOT NULL,
            fixed boolean NOT NULL DEFAULT false,
            PRIMARY KEY (environment_id, organization_id, issue_id),
            FOREIGN KEY (environment_id, organization_id, plugin_id)
                REFERENCES plugins.plugin_package (environment_id, organization_id, plugin_id)
        )
    """)
    op.execute("""
        CREATE TABLE plugins.credential_broker_binding (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            binding_id uuid NOT NULL,
            plugin_id uuid NOT NULL,
            token_endpoint varchar(512) NOT NULL,
            delegated_scopes jsonb NOT NULL,
            client_id varchar(128) NOT NULL,
            client_secret_cipher bytea NOT NULL,
            secret_mask varchar(64) NOT NULL,
            kms_key_ref varchar(256) NOT NULL,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, binding_id),
            UNIQUE (environment_id, organization_id, plugin_id, binding_id)
        )
    """)
    op.execute("""
        CREATE TABLE plugins.plugin_installation (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            installation_id uuid NOT NULL,
            plugin_id uuid NOT NULL,
            plugin_version varchar(64) NOT NULL,
            canary_pct integer NOT NULL CHECK (canary_pct BETWEEN 0 AND 100),
            state varchar(24) NOT NULL CHECK (state IN (
                'Installing', 'Active', 'DriftBlocked', 'EmergencyDisabled', 'Uninstalled'
            )),
            rollback_version varchar(64),
            credential_binding_id uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, installation_id),
            FOREIGN KEY (environment_id, organization_id, plugin_id, credential_binding_id)
                REFERENCES plugins.credential_broker_binding (environment_id, organization_id,
                    plugin_id, binding_id)
        )
    """)
    op.execute("""
        CREATE TABLE plugins.mcp_drift_record (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            drift_id uuid NOT NULL,
            installation_id uuid NOT NULL,
            mcp_service_id varchar(36) NOT NULL,
            mcp_environment_id varchar(36) GENERATED ALWAYS AS (environment_id::text) STORED,
            mcp_organization_id varchar(36) GENERATED ALWAYS AS (organization_id::text) STORED,
            mcp_service_name varchar(200) NOT NULL,
            drift_kind varchar(32) NOT NULL CHECK (
                drift_kind IN ('TOOL_ADDED_REMOVED', 'SCHEMA_CHANGED', 'DESCRIPTION_TAMPERED')
            ),
            baseline_digest char(64) NOT NULL,
            remote_digest char(64) NOT NULL,
            diffs_json jsonb NOT NULL,
            status varchar(24) NOT NULL CHECK (
                status IN ('DriftBlocked', 'Active', 'EmergencyDisabled')
            ),
            detected_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, drift_id),
            FOREIGN KEY (environment_id, organization_id, installation_id)
                REFERENCES plugins.plugin_installation (environment_id, organization_id,
                    installation_id),
            FOREIGN KEY (mcp_environment_id, mcp_organization_id, mcp_service_id)
                REFERENCES tooling.mcp_service (environment_id, organization_id, service_id)
        )
    """)
    op.execute("""
        CREATE TABLE plugins.emergency_disable_receipt (
            environment_id uuid NOT NULL,
            receipt_id uuid NOT NULL,
            scope varchar(24) NOT NULL CHECK (scope IN ('GLOBAL', 'ORGANIZATION')),
            target_organization_id uuid,
            actor_id uuid NOT NULL,
            audit_organization_id uuid,
            audit_event_id uuid,
            reason text NOT NULL CHECK (reason ~ '\\S'),
            disabled_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, receipt_id),
            CHECK ((scope = 'GLOBAL') = (target_organization_id IS NULL)),
            CHECK ((audit_organization_id IS NULL) = (audit_event_id IS NULL)),
            CHECK (target_organization_id IS NULL OR audit_organization_id IS NULL
                OR target_organization_id = audit_organization_id),
            FOREIGN KEY (environment_id, audit_organization_id, audit_event_id)
                REFERENCES governance.audit_event (environment_id, organization_id, event_id)
        )
    """)
    environment = "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid"
    current_organization = "NULLIF(current_setting('senly.organization_id', true), '')::uuid"
    for table in TABLES:
        relation = f"plugins.{table}"
        organization = f"organization_id = {current_organization}"
        if table == "emergency_disable_receipt":
            organization = f"(scope = 'GLOBAL' OR target_organization_id = {current_organization})"
        scope = f"{environment} AND {organization}"
        op.execute(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {relation} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_rows ON {relation} USING ({scope}) WITH CHECK ({scope})")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="plugins")
    op.execute("DROP SCHEMA plugins")
