from alembic import op

revision = "0146_ontology_strong_typing"
down_revision = "0145_harness_governance"
branch_labels = None
depends_on = None

TABLES = (
    "strong_object_type", "strong_link_type", "semantic_interface", "action_type_definition",
    "security_marking", "lineage_edge", "action_proposal",
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ontology.strong_object_type (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            object_type_id uuid NOT NULL,
            legacy_object_id varchar(64),
            legacy_environment_id varchar(36) GENERATED ALWAYS AS (environment_id::text) STORED,
            legacy_organization_id varchar(36) GENERATED ALWAYS AS (organization_id::text) STORED,
            code varchar(128) NOT NULL,
            name varchar(200) NOT NULL,
            mode varchar(32) NOT NULL CHECK (mode IN ('StrongTyped', 'LegacyTextReadonly')),
            revision varchar(64) NOT NULL,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            implements_interfaces jsonb NOT NULL DEFAULT '[]'::jsonb,
            properties_schema jsonb NOT NULL,
            status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, object_type_id),
            UNIQUE (environment_id, organization_id, code, revision),
            FOREIGN KEY (legacy_environment_id, legacy_organization_id, legacy_object_id)
                REFERENCES ontology.object_definition (environment_id, organization_id, object_id)
        )
    """)
    op.execute("""
        CREATE TABLE ontology.strong_link_type (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            link_type_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            source_object_type_id uuid NOT NULL,
            target_object_type_id uuid NOT NULL,
            cardinality varchar(24) NOT NULL CHECK (cardinality IN (
                'ONE_TO_ONE', 'ONE_TO_MANY', 'MANY_TO_ONE', 'MANY_TO_MANY'
            )),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
            PRIMARY KEY (environment_id, organization_id, link_type_id),
            FOREIGN KEY (environment_id, organization_id, source_object_type_id)
                REFERENCES ontology.strong_object_type (environment_id, organization_id,
                    object_type_id),
            FOREIGN KEY (environment_id, organization_id, target_object_type_id)
                REFERENCES ontology.strong_object_type (environment_id, organization_id,
                    object_type_id)
        )
    """)
    op.execute("""
        CREATE TABLE ontology.semantic_interface (
            environment_id uuid NOT NULL,
            interface_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            name varchar(200) NOT NULL,
            required_fields jsonb NOT NULL,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            PRIMARY KEY (environment_id, interface_id),
            UNIQUE (environment_id, code)
        )
    """)
    op.execute("""
        CREATE TABLE ontology.action_type_definition (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            action_type_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            target_object_type_id uuid NOT NULL,
            input_schema jsonb NOT NULL,
            requires_approval boolean NOT NULL DEFAULT true,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
            PRIMARY KEY (environment_id, organization_id, action_type_id),
            UNIQUE (environment_id, organization_id, code),
            FOREIGN KEY (environment_id, organization_id, target_object_type_id)
                REFERENCES ontology.strong_object_type (environment_id, organization_id,
                    object_type_id)
        )
    """)
    op.execute("""
        CREATE TABLE ontology.security_marking (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            marking_id uuid NOT NULL,
            target_scope varchar(16) NOT NULL CHECK (
                target_scope IN ('OBJECT', 'PROPERTY', 'LINK')
            ),
            target_ref varchar(256) NOT NULL,
            allowed_roles jsonb NOT NULL,
            deny_policy varchar(32) NOT NULL CHECK (
                deny_policy IN ('REDACT_FIELD', 'DENY_403_TRUNCATE')
            ),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            PRIMARY KEY (environment_id, organization_id, marking_id)
        )
    """)
    op.execute("""
        CREATE TABLE ontology.lineage_edge (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            edge_id uuid NOT NULL,
            upstream_kind varchar(24) NOT NULL CHECK (
                upstream_kind IN ('SOURCE', 'PRODUCT', 'ONTOLOGY', 'RULE', 'PLUGIN')
            ),
            upstream_id uuid NOT NULL,
            upstream_revision varchar(64) NOT NULL,
            downstream_kind varchar(24) NOT NULL CHECK (
                downstream_kind IN ('PRODUCT', 'ONTOLOGY', 'PLUGIN', 'SKILL',
                    'WORKFLOW', 'APPLICATION')
            ),
            downstream_id uuid NOT NULL,
            downstream_revision varchar(64) NOT NULL,
            revalidation_state varchar(32) NOT NULL CHECK (
                revalidation_state IN ('VALID', 'REVALIDATION_REQUIRED')
            ),
            PRIMARY KEY (environment_id, organization_id, edge_id),
            UNIQUE (environment_id, organization_id, upstream_kind, upstream_id, downstream_kind,
                downstream_id),
            CHECK (NOT (upstream_kind = downstream_kind AND upstream_id = downstream_id))
        )
    """)
    op.execute("""
        CREATE INDEX idx_lineage_downstream
        ON ontology.lineage_edge (environment_id, organization_id, downstream_kind, downstream_id,
            revalidation_state)
    """)
    op.create_unique_constraint(
        "wait_step_identity", "wait",
        ["environment_id", "organization_id", "run_id", "step_id", "wait_id"],
        schema="runtime",
    )
    op.execute("""
        CREATE TABLE ontology.action_proposal (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            proposal_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step_id uuid NOT NULL,
            action_type_ref varchar(128) NOT NULL,
            target_object_id uuid NOT NULL,
            staged_source_version bigint NOT NULL CHECK (staged_source_version >= 1),
            current_source_version bigint NOT NULL CHECK (current_source_version >= 1),
            business_key varchar(256) NOT NULL,
            params_digest char(64) NOT NULL,
            parameters jsonb NOT NULL,
            precheck_status varchar(16) NOT NULL CHECK (precheck_status IN ('Passed', 'Failed')),
            state varchar(24) NOT NULL CHECK (state IN (
                'Staged', 'RuleValidated', 'ApprovalPending', 'Approved', 'Dispatching',
                'Verified', 'Unknown', 'Rejected', 'Failed', 'Expired'
            )),
            approver_id uuid NOT NULL,
            wait_id uuid,
            cp03_action_id uuid,
            source_receipt_ref varchar(256),
            decision_reason text,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, proposal_id),
            UNIQUE (environment_id, organization_id, business_key),
            FOREIGN KEY (environment_id, organization_id, run_id, step_id)
                REFERENCES runtime.step (environment_id, organization_id, run_id, step_id),
            FOREIGN KEY (environment_id, organization_id, run_id, step_id, wait_id)
                REFERENCES runtime.wait (environment_id, organization_id, run_id, step_id, wait_id),
            FOREIGN KEY (environment_id, organization_id, cp03_action_id)
                REFERENCES integration.action_intent (environment_id, organization_id, action_id)
        )
    """)
    environment = "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid"
    organization = (
        "organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
    )
    for table in TABLES:
        relation = f"ontology.{table}"
        scope = environment
        if table != "semantic_interface":
            scope = f"{scope} AND {organization}"
        op.execute(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {relation} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_rows ON {relation} USING ({scope}) WITH CHECK ({scope})")

    # OFFSET 保证视图本身不可更新，调用者继续受原表 RLS 限制。
    op.execute("""
        CREATE VIEW ontology.v_legacy_0142_object_readonly
        WITH (security_invoker = true, security_barrier = true) AS
        SELECT environment_id::uuid AS environment_id, organization_id::uuid AS organization_id,
            object_id, name, kind, identifier, version::text AS revision, fields_text,
            relation_endpoint, cardinality, source_mapping, permission, status, updated_at
        FROM ontology.object_definition
        OFFSET 0
    """)


def downgrade() -> None:
    op.execute("DROP VIEW ontology.v_legacy_0142_object_readonly")
    for table in reversed(TABLES):
        op.drop_table(table, schema="ontology")
    op.drop_constraint("wait_step_identity", "wait", schema="runtime", type_="unique")
