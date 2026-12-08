import json
from typing import Any

from sqlalchemy import text

from .business_domains import seed_business_domains
from .common import DemoSeedContext, set_rls
from .governance_v18 import seed_governance_v18
from .platform_domains import seed_platform_domains

SUMMARY_TARGETS: tuple[tuple[str, str, str, bool], ...] = (
    ("harness", "sandbox_profile", "harness", False),
    ("harness", "profile_revision", "harness", True),
    ("harness", "harness_profile_binding", "harness", True),
    ("harness", "hook_policy", "harness", True),
    ("harness", "hook_decision_record", "harness", True),
    ("harness", "sandbox_execution_record", "harness", True),
    ("harness", "trajectory_snapshot", "harness", True),
    ("harness", "online_eval_rule", "harness", True),
    ("harness", "online_eval_task", "harness", True),
    ("harness", "golden_sample_candidate", "harness", True),
    ("ontology", "strong_object_type", "ontology", True),
    ("ontology", "strong_link_type", "ontology", True),
    ("ontology", "semantic_interface", "ontology", False),
    ("ontology", "action_type_definition", "ontology", True),
    ("ontology", "security_marking", "ontology", True),
    ("ontology", "source_object", "ontology", True),
    ("ontology", "source_link", "ontology", True),
    ("ontology", "lineage_edge", "ontology", True),
    ("ontology", "action_proposal", "ontology", True),
    ("ontology", "object_definition", "ontology", True),
    ("ontology", "object_relation", "ontology", True),
    ("ontology", "rule_definition", "ontology", True),
    ("plugins", "plugin_package", "plugins", True),
    ("plugins", "plugin_installation", "plugins", True),
    ("plugins", "plugin_scan_issue", "plugins", True),
    ("plugins", "credential_broker_binding", "plugins", True),
    ("plugins", "mcp_reviewed_baseline", "plugins", True),
    ("plugins", "mcp_drift_record", "plugins", True),
    ("operations", "inventory_exception", "operations", True),
    ("operations", "inventory_recommendation", "operations", True),
    ("operations", "approval_application", "operations", True),
    ("operations", "analysis_issue", "operations", True),
    ("operations", "metric_definition", "operations", True),
    ("operations", "metric_query", "operations", True),
    ("fulfillment", "source_request", "fulfillment", True),
    ("fulfillment", "fulfillment_record", "fulfillment", True),
    ("fulfillment", "business_acceptance", "fulfillment", True),
    ("fulfillment", "difference_record", "fulfillment", True),
    ("pharmacy", "pharmacy_material", "pharmacy", True),
    ("pharmacy", "pharmacy_task", "pharmacy", True),
    ("pharmacy", "pharmacy_review", "pharmacy", True),
    ("suppliers", "supplier_profile", "suppliers", True),
    ("suppliers", "supplier_material", "suppliers", True),
    ("suppliers", "supplier_review", "suppliers", True),
    ("suppliers", "supplier_submission", "suppliers", True),
    ("training", "course", "training", True),
    ("training", "enrollment", "training", True),
    ("training", "attempt", "training", True),
    ("support", "ticket", "support", True),
    ("support", "reply", "support", True),
    ("membership", "campaign", "membership", True),
    ("membership", "member_consent", "membership", True),
    ("membership", "outreach_request", "membership", True),
    ("recall", "notice", "recall", True),
    ("recall", "store_task", "recall", True),
    ("replenishment", "plan", "replenishment", True),
    ("followup", "task", "followup", True),
    ("opportunities", "service_request", "opportunities", True),
    ("opportunities", "planning_scene", "opportunities", True),
    ("opportunities", "scene_evidence", "opportunities", True),
    ("opportunities", "scene_score", "opportunities", True),
    ("opportunities", "scene_roadmap", "opportunities", True),
    ("readiness", "use_case", "readiness", True),
    ("readiness", "readiness_record", "readiness", True),
    ("readiness", "resource_decision", "readiness", True),
    ("acceptance", "acceptance", "acceptance", True),
    ("acceptance", "verification_item", "acceptance", True),
    ("acceptance", "handover", "acceptance", True),
    ("adoption", "adoption_cohort", "adoption", True),
    ("adoption", "adoption_task", "adoption", True),
    ("adoption", "value_record", "adoption", True),
    ("adoption", "support_item", "adoption", True),
    ("adoption", "expansion_review", "adoption", True),
    ("conversation", "thread", "conversation", True),
    ("conversation", "message", "conversation", True),
    ("conversation", "retrieval", "conversation", True),
    ("conversation", "feedback", "conversation", True),
    ("model_gateway", "model_resource", "model_gateway", True),
    ("metering", "budget_scope", "model_gateway", True),
    ("metering", "model_call", "model_gateway", True),
    ("metering", "usage_record", "model_gateway", True),
    ("knowledge", "document", "knowledge", True),
    ("knowledge", "chunk", "knowledge", True),
    ("knowledge", "submission", "knowledge", True),
    ("tooling", "tool", "tooling", True),
    ("tooling", "api_registry", "tooling", True),
    ("tooling", "mcp_service", "tooling", True),
    ("tooling", "call_record", "tooling", True),
    ("tooling", "access_grant", "tooling", True),
    ("tooling", "prompt_template", "tooling", True),
    ("integration", "action_intent", "integration", True),
    ("semantics", "metric_definition", "semantics", True),
    ("semantics", "object_mapping", "semantics", True),
    ("catalog", "project", "catalog", True),
    ("catalog", "application", "catalog", True),
    ("runtime", "run", "runtime", True),
    ("runtime", "wait", "runtime", True),
    ("runtime", "cron_schedule", "runtime", True),
    ("identity", "principal", "identity", False),
    ("identity", "managed_resource", "identity", True),
    ("identity", "admin_role", "identity", False),
    ("data", "source_connection", "data", True),
    ("data", "data_table", "data", True),
    ("data", "data_record", "data", True),
    ("data", "sync_batch", "data", True),
    ("cases", "business_case", "cases", True),
    ("cases", "work_item", "cases", True),
    ("assets", "content", "assets", True),
    ("assets", "revision", "assets", True),
    ("desktop", "desktop_session", "desktop", True),
    ("desktop", "client_release", "desktop", True),
    ("context", "context_target", "context", True),
    ("context", "context_grant", "context", True),
    ("context", "voice_transcript", "context", True),
    ("personal", "notification_message", "personal", True),
)


def seed_rich_demo_data(ctx: DemoSeedContext) -> dict[str, int]:
    refs = seed_platform_domains(ctx)
    seed_business_domains(ctx)
    seed_governance_v18(ctx, refs)

    summary: dict[str, int] = {}
    for schema, table_name, engine_key, has_org in SUMMARY_TARGETS:
        engine = ctx.engines[engine_key]
        with engine.begin() as conn:
            set_rls(conn, ctx.environment_id, ctx.organization_id)
            where = "environment_id::text = :env" + (
                " AND organization_id::text = :org" if has_org else ""
            )
            params: dict[str, Any] = {"env": str(ctx.environment_id)}
            if has_org:
                params["org"] = str(ctx.organization_id)
            summary[f"{schema}.{table_name}"] = int(
                conn.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{table_name}" WHERE {where}'),
                    params,
                ).scalar_one()
            )
    (ctx.output_dir / "demo-seed-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary


__all__ = ["DemoSeedContext", "seed_rich_demo_data"]
