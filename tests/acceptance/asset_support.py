from typing import Any
from uuid import UUID, uuid4

from starlette.testclient import TestClient


def skill_definition(profile_id: UUID) -> dict[str, Any]:
    return {
        "purpose": "SIMULATED代码变更审查",
        "allowed_roles": ["研发工程师"],
        "instruction_ref": str(uuid4()),
        "input_schema_ref": str(uuid4()),
        "output_schema_ref": str(uuid4()),
        "precondition_ref": str(uuid4()),
        "workflow_ref": str(uuid4()),
        "human_decision_ref": str(uuid4()),
        "tool_versions": [],
        "model_versions": [],
        "knowledge_manifest": None,
        "context_profile_ref": str(profile_id),
        "required_permissions": ["repository.read"],
        "budget_scope_id": str(uuid4()),
        "completion_rule": str(uuid4()),
        "exception_rule_ref": str(uuid4()),
        "output_template_ref": str(uuid4()),
        "supporting_files": [],
        "business_evidence_refs": ["SIMULATED审查依据"],
        "sample_refs": [],
    }


def context_definition() -> dict[str, Any]:
    return {
        "purpose": "SIMULATED代码变更上下文",
        "allowed_roles": ["研发工程师"],
        "access_scope_ref": str(uuid4()),
        "resource_versions": [],
        "source_use_policy_ref": str(uuid4()),
        "freshness_policy_ref": str(uuid4()),
        "retention_policy_id": str(uuid4()),
        "citation_policy_ref": str(uuid4()),
        "sensitive_policy_ref": str(uuid4()),
        "task_state_policy_ref": str(uuid4()),
        "memory_policy_ref": None,
        "budget_scope_id": str(uuid4()),
        "max_context_tokens": 32000,
        "output_reserved_tokens": 4000,
    }


def publish_revision(
    client: TestClient,
    headers: dict[str, str],
    revision: dict[str, Any],
    dependency_versions: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    dependencies = [] if dependency_versions is None else dependency_versions
    path = "/api/v1/asset-revisions/" + revision["asset_revision_id"]
    checked = client.post(
        path + "/validate",
        json={"revision": "1", "dependency_versions": dependencies},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert checked.status_code == 200 and checked.json()["passed"] is True, checked.text
    evaluation = checked.json()["validation_id"]
    submitted = client.post(
        path + "/submit",
        json={
            "revision": "1",
            "reason": "SIMULATED提交职责审核",
            "evaluation_ref": evaluation,
            "dependency_versions": dependencies,
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"2"'},
    )
    assert submitted.status_code == 202 and submitted.json()["status"] == "ReviewPending"
    reviewed = client.post(
        path + "/review",
        json={
            "revision": "1",
            "reason": "SIMULATED责任岗位审核",
            "evaluation_ref": evaluation,
            "decision": "APPROVE",
            "evidence_refs": ["SIMULATED职责检查记录"],
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"3"'},
    )
    assert reviewed.status_code == 200 and reviewed.json()["review_state"] == "Approved"
    published = client.post(
        path + "/publish",
        json={
            "revision": "1",
            "reason": "SIMULATED发布职责配置",
            "review_ref": reviewed.json()["review_ref"],
            "evaluation_ref": evaluation,
            "dependency_versions": dependencies,
        },
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"4"'},
    )
    assert published.status_code == 200 and published.json()["status"] == "Published"
    return published.json()
