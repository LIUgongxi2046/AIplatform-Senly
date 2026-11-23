import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from senly.data.service import seed_reference_data as seed_data
from senly.governance.audit import AuditStore
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.tooling.service import seed_reference_data as seed_tools
from sqlalchemy import create_engine, text

from tests.acceptance.group9_support import DEVELOPER, OntologyEnvironment, schemas

OBJECT_GRANTS = {
    "business_object.read",
    "business_object.create",
    "business_object.validate",
    "business_object.publish",
    "business_rule.read",
    "business_rule.create",
    "business_rule.update_draft",
    "business_rule.validate",
    "business_rule.publish",
}


def object_body(identifier: str = "OBJ-STORE") -> dict[str, object]:
    return {
        "name": "门店",
        "kind": "OBJECT_TYPE",
        "identifier": identifier,
        "fields_text": "store_id",
        "relation_endpoint": "Store → StockBatch → ReplenishmentDraft",
        "cardinality": "门店与商品对应多个批次，草稿绑定一个来源快照",
        "valid_from": "2026-11-01T00:00:00Z",
        "valid_until": "2027-10-31T00:00:00Z",
        "source_mapping": "SRC-MDM",
        "permission": "组织 + 岗位 + 业务对象范围",
    }


def test_object_lifecycle(ontology: OntologyEnvironment) -> None:
    created = ontology.client.post(
        "/api/v1/objects",
        json=object_body(),
        headers=ontology.headers(OBJECT_GRANTS, key="obj-create-1"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["status"] == "Draft"
    assert view["identifier"] == "OBJ-STORE"
    object_id = view["object_id"]

    fetched = ontology.client.get(
        f"/api/v1/objects/{object_id}",
        headers=ontology.headers(OBJECT_GRANTS),
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["name"] == "门店"

    listed = ontology.client.get(
        "/api/v1/objects",
        headers=ontology.headers(OBJECT_GRANTS),
    )
    assert listed.status_code == 200, listed.text
    assert any(item["object_id"] == object_id for item in listed.json()["items"])


def test_object_validate_and_publish(ontology: OntologyEnvironment) -> None:
    created = ontology.client.post(
        "/api/v1/objects",
        json=object_body("OBJ-STORE-2"),
        headers=ontology.headers(OBJECT_GRANTS, key="obj-create-2"),
    )
    assert created.status_code == 201, created.text
    object_id = created.json()["object_id"]

    published_early = ontology.client.post(
        f"/api/v1/objects/{object_id}/publish",
        json={
            "reason": "对象与关系定义已核对",
            "compatibility": "字段向后兼容",
            "impact_snapshot": "无登记消费者变更",
            "review": "发布前已检查依赖",
        },
        headers=ontology.headers(OBJECT_GRANTS, key="obj-publish-early"),
    )
    assert published_early.status_code == 409, published_early.text

    validated = ontology.client.post(
        f"/api/v1/objects/{object_id}/validate",
        json={"reason": "核对对象与关系端点"},
        headers=ontology.headers(OBJECT_GRANTS, key="obj-validate-2"),
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["status"] == "Ready"

    replayed = ontology.client.post(
        f"/api/v1/objects/{object_id}/validate",
        json={"reason": "核对对象与关系端点"},
        headers=ontology.headers(OBJECT_GRANTS, key="obj-validate-2"),
    )
    assert replayed.status_code == 200, replayed.text
    assert replayed.json()["object_id"] == object_id

    published = ontology.client.post(
        f"/api/v1/objects/{object_id}/publish",
        json={
            "reason": "对象与关系定义已核对",
            "compatibility": "字段向后兼容",
            "impact_snapshot": "无登记消费者变更",
            "review": "发布前已检查依赖",
        },
        headers=ontology.headers(OBJECT_GRANTS, key="obj-publish-2"),
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "Published"


def test_object_identifier_conflict(ontology: OntologyEnvironment) -> None:
    first = ontology.client.post(
        "/api/v1/objects",
        json=object_body("OBJ-DUP"),
        headers=ontology.headers(OBJECT_GRANTS, key="obj-dup-1"),
    )
    assert first.status_code == 201, first.text
    second = ontology.client.post(
        "/api/v1/objects",
        json=object_body("OBJ-DUP"),
        headers=ontology.headers(OBJECT_GRANTS, key="obj-dup-2"),
    )
    assert second.status_code == 409, second.text


def test_rule_lifecycle(ontology: OntologyEnvironment) -> None:
    rule_body = {
        "name": "门店归属与营业状态规则",
        "kind": "COMPUTATION_RULE",
        "inputs_text": "门店营业状态与组织归属",
        "outputs_text": "确定门店归属组织与营业状态有效性",
        "unit": "门店",
        "subject": "广东 / 华东组织",
        "approval": "领域负责人复核",
        "tool": "CP03 受控动作",
        "unique_key": "rule-store-1",
        "completion_state": "阻断当前对象并保留原因",
        "description": "门店归属组织，营业状态按有效期管理",
    }
    created = ontology.client.post(
        "/api/v1/rules",
        json=rule_body,
        headers=ontology.headers(OBJECT_GRANTS, key="rule-create-1"),
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["rule_id"]

    validated = ontology.client.post(
        f"/api/v1/rules/{rule_id}/validate",
        json={"reason": "核对规则输入输出与授权范围"},
        headers=ontology.headers(OBJECT_GRANTS, key="rule-validate-1"),
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["status"] == "Ready"

    rule_path = f"/api/v1/rules/{rule_id}"
    publish_input = {
        "reason": "规则已核对",
        "compatibility": "字段向后兼容",
        "impact_snapshot": "无登记消费者变更",
        "review": "发布前已检查依赖",
    }
    headers = ontology.headers(OBJECT_GRANTS, key="rule-publish-1")
    stale = ontology.client.post(
        f"{rule_path}/publish", json=publish_input, headers={**headers, "If-Match": '"2"'}
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "ONTOLOGY_VERSION_CONFLICT"
    unpublished = ontology.client.get(
        rule_path, params={"revision": "1"}, headers=ontology.headers(OBJECT_GRANTS)
    )
    assert unpublished.status_code == 404, unpublished.text
    headers["If-Match"] = validated.headers["ETag"]

    def publish():
        return ontology.client.post(f"{rule_path}/publish", json=publish_input, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as requests:
        concurrent = requests.submit(publish)
        published = publish()
        replayed = concurrent.result()
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "Published"
    assert replayed.status_code == 200, replayed.text
    assert replayed.json() == published.json()
    for field in ("compatibility", "impact_snapshot", "review"):
        changed = ontology.client.post(
            f"{rule_path}/publish", json={**publish_input, field: "当前依据已变更"}, headers=headers
        )
        assert changed.status_code == 409, changed.text
        assert changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    release = ontology.client.get(
        rule_path, params={"revision": published.json()["version"]},
        headers=ontology.headers(OBJECT_GRANTS),
    )
    assert release.status_code == 200, release.text
    assert release.json() == published.json()
    missing = ontology.client.get(
        rule_path, params={"revision": "2"}, headers=ontology.headers(OBJECT_GRANTS)
    )
    assert missing.status_code == 404, missing.text

    with ontology.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :environment, true), "
                 "set_config('senly.organization_id', :organization, true)"),
            {
                "environment": str(ontology.environment_id),
                "organization": str(ontology.organization_id),
            },
        )
        snapshot = connection.execute(
            text("SELECT response, request_basis FROM ontology.command "
                 "WHERE operation='business_rule.publish' AND resource_id=:rule"),
            {"rule": rule_id},
        ).one()
        assert snapshot.response == published.json()
        assert snapshot.request_basis["input"] == publish_input
        assert snapshot.request_basis["expected_version"] == published.json()["version"]

    edited = ontology.client.patch(
        rule_path,
        json={**rule_body, "description": "门店组织归属变更自有效日期起生效"},
        headers={**ontology.headers(OBJECT_GRANTS), "If-Match": published.headers["ETag"]},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == "2"
    assert edited.json()["status"] == "Draft"
    assert edited.json()["validation_state"] == "NOT_RUN"
    current = ontology.client.get(rule_path, headers=ontology.headers(OBJECT_GRANTS))
    assert current.status_code == 200, current.text
    assert current.json() == edited.json()

    original = ontology.client.get(
        rule_path, params={"revision": "1"}, headers=ontology.headers(OBJECT_GRANTS)
    )
    assert original.status_code == 200, original.text
    assert original.json() == published.json()
    missing_version = ontology.client.patch(
        rule_path, json=rule_body, headers=ontology.headers(OBJECT_GRANTS)
    )
    assert missing_version.status_code == 428, missing_version.text
    stale_edit = ontology.client.patch(
        rule_path, json=rule_body,
        headers={**ontology.headers(OBJECT_GRANTS), "If-Match": published.headers["ETag"]},
    )
    assert stale_edit.status_code == 409, stale_edit.text
    early_publish = ontology.client.post(
        f"{rule_path}/publish", json=publish_input,
        headers={**ontology.headers(OBJECT_GRANTS, key="rule-publish-2"),
                 "If-Match": edited.headers["ETag"]},
    )
    assert early_publish.status_code == 409, early_publish.text
    previous_validation = ontology.client.post(
        f"{rule_path}/validate", json={"reason": "核对规则输入输出与授权范围"},
        headers=ontology.headers(OBJECT_GRANTS, key="rule-validate-1"),
    )
    assert previous_validation.status_code == 409, previous_validation.text
    assert previous_validation.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    validated_edit = ontology.client.post(
        f"{rule_path}/validate", json={"reason": "核对修订后的营业状态生效条件"},
        headers={**ontology.headers(OBJECT_GRANTS, key="rule-validate-2"),
                 "If-Match": edited.headers["ETag"]},
    )
    assert validated_edit.status_code == 200, validated_edit.text
    assert validated_edit.json()["status"] == "Ready"
    second = ontology.client.post(
        f"{rule_path}/publish", json=publish_input,
        headers={**ontology.headers(OBJECT_GRANTS, key="rule-publish-2"),
                 "If-Match": validated_edit.headers["ETag"]},
    )
    assert second.status_code == 200, second.text
    assert second.json()["description"] == edited.json()["description"]
    assert second.json()["version"] == "2"
    for revision, issued in (("1", published), ("2", second)):
        stored = ontology.client.get(
            rule_path, params={"revision": revision}, headers=ontology.headers(OBJECT_GRANTS)
        )
        assert stored.status_code == 200, stored.text
        assert stored.json() == issued.json()


def test_action_draft_keeps_scoped_source_and_tool_revision(ontology: OntologyEnvironment) -> None:
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    now = datetime.now(UTC)
    grants = OBJECT_GRANTS | {"tool.read", "source_connection.read"}
    scope = {
        "environment": str(ontology.environment_id), "organization": str(ontology.organization_id)
    }
    policies = SimulatedRetentionPolicySource((RetentionPolicy(
        environment_id=ontology.environment_id,
        organization_id=ontology.organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR29-tool-catalog",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
    ),))
    seed_data(admin, ontology.environment_id, ontology.organization_id, actor_id=DEVELOPER)
    seed_tools(admin, ontology.environment_id, ontology.organization_id,
               actor_id=DEVELOPER, audit=AuditStore(schemas()), policies=policies)
    other_org = uuid4()
    seed_data(admin, ontology.environment_id, other_org, actor_id=DEVELOPER)
    with admin.connect() as connection:
        source = text("""
            SELECT resource_id FROM data.source_connection
            WHERE environment_id=:environment AND organization_id=:organization
                AND source_id='SRC-INV'
        """)
        source_id = connection.execute(source, scope).scalar_one()
        other_source_id = connection.execute(
            source, {**scope, "organization": str(other_org)}
        ).scalar_one()
        tool_id, tool_revision = connection.execute(text("""
            SELECT resource_id, revision FROM tooling.tool
            WHERE environment_id=:environment AND organization_id=:organization
                AND tool_id='TOOL-REPLENISH'
        """), scope).one()
    admin.dispose()

    tools_schema = "urn:senly:lld:tools:1.0.0#/$defs/"
    definition = {
        "kind": "ACTION",
        "name": "创建补货草稿",
        "description": "按当前库存和已发布补货工具生成补货草稿",
        "allowed_subject_policy_ref": str(uuid4()),
        "current_state_schema_ref": tools_schema + "BusinessObjectResult",
        "parameter_schema_ref": tools_schema + "PrepareActionInput",
        "precondition_ref": str(uuid4()),
        "approval_policy_ref": str(uuid4()),
        "idempotency_policy_ref": str(uuid4()),
        "business_key_schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/UUID",
        "tool_binding": {"resource_id": str(tool_id), "revision": str(tool_revision)},
        "source_id": str(source_id),
        "completion_evidence_schema_ref": tools_schema + "ActionResult",
        "scope_ref": str(uuid4()),
        "owner_id": str(DEVELOPER),
    }
    headers = ontology.headers(grants, key="action-draft")
    for permission in ("tool.read", "source_connection.read"):
        denied = ontology.client.post(
            "/api/v1/rules", json={"definition": definition},
            headers=ontology.headers(grants - {permission}, key="action-draft"),
        )
        assert denied.status_code == 403, denied.text
    draft = ontology.client.post("/api/v1/rules", json={"definition": definition}, headers=headers)
    assert draft.status_code == 201, draft.text
    saved = draft.json()
    assert saved["status"] == "Draft"
    assert saved["definition"] == definition
    path = f"/api/v1/rules/{saved['rule_id']}"
    detail = ontology.client.get(path, headers=ontology.headers(grants))
    assert detail.status_code == 200, detail.text
    assert detail.json()["definition"] == definition
    repeated = ontology.client.post(
        "/api/v1/rules", json={"definition": definition}, headers=headers
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["rule_id"] == saved["rule_id"]
    for update in (
        {"source_id": str(other_source_id)},
        {"tool_binding": {"resource_id": str(tool_id), "revision": str(tool_revision + 1)}},
    ):
        rejected = ontology.client.patch(
            path, json={"definition": {**definition, **update}},
            headers={**ontology.headers(grants), "If-Match": draft.headers["ETag"]},
        )
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["code"] == "ONTOLOGY_DEPENDENCY_BLOCKED"
    updated_definition = {**definition, "description": "保留来源版本以核对补货草稿"}
    edited = ontology.client.patch(
        path, json={"definition": updated_definition},
        headers={**ontology.headers(grants), "If-Match": draft.headers["ETag"]},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == "2"
    assert edited.json()["definition"] == updated_definition
    blocked = ontology.client.post(
        f"{path}/validate", json={"reason": "核对尚未登记的原审批及前置条件"},
        headers=ontology.headers(grants, key="action-validation"),
    )
    assert blocked.status_code == 409, blocked.text
    current = ontology.client.get(path, headers=ontology.headers(grants))
    assert current.status_code == 200, current.text
    assert current.json() == edited.json()


def test_relations_and_impact_empty(ontology: OntologyEnvironment) -> None:
    created = ontology.client.post(
        "/api/v1/objects",
        json=object_body("OBJ-IMPACT"),
        headers=ontology.headers(OBJECT_GRANTS, key="obj-impact-create"),
    )
    assert created.status_code == 201, created.text
    object_id = created.json()["object_id"]

    impact = ontology.client.get(
        f"/api/v1/objects/{object_id}/impact",
        headers=ontology.headers(OBJECT_GRANTS),
    )
    assert impact.status_code == 200, impact.text
    assert impact.json()["consumers"] == []
    assert impact.json()["compatible"] is True

    relations = ontology.client.get(
        "/api/v1/relations",
        headers=ontology.headers(OBJECT_GRANTS),
    )
    assert relations.status_code == 200, relations.text
    assert isinstance(relations.json()["items"], list)
