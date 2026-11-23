import sqlalchemy as sa
from alembic import op

revision = "0054_domain_scope_policies"
down_revision = "0053_merge_domain_heads"
branch_labels = None
depends_on = None

TABLES = {
    "acceptance": ("acceptance", "command", "handover", "verification_item"),
    "adoption": (
        "adoption_cohort", "adoption_task", "command", "expansion_review", "support_item",
        "value_record",
    ),
    "data": (
        "command", "data_consumer", "data_record", "data_relation", "data_table",
        "data_table_candidate", "recovery_record", "source_connection", "source_quality_rule",
        "structure_change", "sync_batch", "sync_checkpoint", "sync_evidence", "sync_rejection",
    ),
    "fulfillment": (
        "business_acceptance", "command", "completion_review", "difference_record",
        "execution_event", "fulfillment_event", "fulfillment_record", "receipt_evidence",
        "recovery_record", "source_document", "source_request",
    ),
    "ontology": ("command", "consumer", "object_definition", "object_relation", "rule_definition"),
    "operations": (
        "analysis_issue", "approval_application", "command", "inventory_exception",
        "inventory_recommendation", "metric_definition", "metric_query",
    ),
    "opportunities": (
        "command", "planning_scene", "scene_evidence", "scene_exit", "scene_review",
        "scene_roadmap", "scene_score", "service_request", "service_request_revision",
    ),
    "pharmacy": ("command", "pharmacy_material", "pharmacy_review", "pharmacy_task"),
    "semantics": ("command", "metric_definition", "object_mapping"),
    "suppliers": (
        "command", "supplier_material", "supplier_profile", "supplier_review",
        "supplier_submission",
    ),
    "tooling": (
        "access_grant", "api_registry", "api_version", "call_record", "command",
        "inventory_snapshot", "mcp_capability", "mcp_service", "prompt_template",
        "replenishment_draft", "resource_document", "store_metric", "tool", "tool_version",
        "verification_run",
    ),
}


def upgrade() -> None:
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
    )
    for schema, tables in TABLES.items():
        for table in tables:
            qualified = f'"{schema}"."{table}"'
            op.execute(sa.text(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY"))
            op.execute(sa.text(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY"))
            op.execute(sa.text(
                f"CREATE POLICY scoped_access ON {qualified} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            ))


def downgrade() -> None:
    raise RuntimeError("领域范围保护不允许自动降级")
