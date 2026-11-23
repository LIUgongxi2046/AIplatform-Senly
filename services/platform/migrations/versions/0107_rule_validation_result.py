import sqlalchemy as sa
from alembic import op

revision = "0107_rule_validation_result"
down_revision = "0106_rule_validation_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "rule_validation_operation_step", "rule_validation_request",
        ["environment_id", "organization_id", "operation_id", "run_id", "step_id"],
        schema="ontology",
    )
    op.create_table(
        "rule_validation_result",
        *[sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "operation_id", "run_id", "step_id",
            "result_ref",
        )],
        sa.Column("output_type", sa.String(32), nullable=False, server_default="step_output"),
        sa.Column("output_version", sa.BigInteger(), nullable=False, server_default=sa.text("1")),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "operation_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "operation_id", "run_id", "step_id"],
            ["ontology.rule_validation_request.environment_id",
             "ontology.rule_validation_request.organization_id",
             "ontology.rule_validation_request.operation_id",
             "ontology.rule_validation_request.run_id",
             "ontology.rule_validation_request.step_id"],
            name="rule_validation_result_request",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "output_type", "step_id",
             "output_version", "result_ref"],
            ["runtime.result.environment_id", "runtime.result.organization_id",
             "runtime.result.run_id", "runtime.result.resource_type", "runtime.result.object_id",
             "runtime.result.version", "runtime.result.result_ref"],
            name="rule_validation_result_output",
        ),
        sa.CheckConstraint(
            "output_type = 'step_output' AND output_version = 1",
            name="rule_validation_result_version",
        ),
        schema="ontology",
    )
    op.execute("""
        ALTER TABLE ontology.rule_validation_result ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ontology.rule_validation_result FORCE ROW LEVEL SECURITY;
        CREATE POLICY rule_validation_result_scope ON ontology.rule_validation_result USING (
            environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid
        )
    """)
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_ontology') THEN
            GRANT SELECT ON ontology.rule_validation_result TO senly_ontology;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_c03_runtime') THEN
            GRANT USAGE ON SCHEMA ontology, data, tooling TO senly_c03_runtime;
            GRANT SELECT ON ontology.rule_validation_request TO senly_c03_runtime;
            GRANT SELECT, INSERT ON ontology.rule_validation_result TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, rule_id, version, status, definition)
                ON ontology.rule_definition TO senly_c03_runtime;
            GRANT UPDATE (status, validation_state, updated_at) ON ontology.rule_definition
                TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id,
                          tool_version, status, mode) ON tooling.tool TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
                ON tooling.tool_version TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, resource_id, status, validation_state)
                ON data.source_connection TO senly_c03_runtime;
            GRANT SELECT ON assets.validation TO senly_c03_runtime;
            GRANT INSERT ON governance.audit_event TO senly_c03_runtime;
            GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_c03_runtime;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("规则验证实际回执不允许自动删除")
