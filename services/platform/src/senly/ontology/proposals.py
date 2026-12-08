from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4, uuid5

from jsonschema import Draft202012Validator
from sqlalchemy import bindparam, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionInput
from senly.contracts.data_models import ActionDefinition
from senly.contracts.governance_upgrade_models import (
    ActionProposal,
    ActionProposalState,
    ObjectTypeDefinition,
    StageOntologyActionInput,
    StageOntologyActionOutput,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.runtime_models import Kind, Question, QuestionType, RunWaitStatus, WaitResult
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.ontology.action_dependencies import current_action_dependencies
from senly.ontology.governance import definition_view
from senly.ontology.governance_store import lock_graph, scoped, table
from senly.ontology.graph import _scope_guard, read_source_version, roles_and_scopes, scope_values
from senly.ontology.security_markings import SecurityMarkings, allows, security_denied
from senly.ontology.service import OntologyFailure
from senly.runtime.admission import ActionPublication
from senly.runtime.lifecycle import TERMINAL_STATES
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope

if TYPE_CHECKING:
    from senly.runtime.service import RunService


WAIT_CONDITION = "ontology-proposal-approval"
STAGE_SCHEMA = "urn:senly:lld:governance-upgrade:1.8.0#/$defs/StageOntologyActionOutput"
ACTION_PRESENTATIONS: dict[str, dict[str, str]] = {
    "HoldStockBatch": {
        "action_label": "暂扣库存批次",
        "approve_button_label": "批准暂扣此批次",
        "expected_impact": "批准后将经 CP03 向源系统提交库存暂扣指令，冻结该批次的可用出库范围。",
    },
    "TransferStockBatch": {
        "action_label": "调拨库存批次",
        "approve_button_label": "批准调拨此批次",
        "expected_impact": "批准后将经 CP03 向源系统创建库存调拨单据。",
    },
}
FIELD_LABELS: dict[str, str] = {
    "batch_id": "批次编号",
    "product_code": "商品编码",
    "expires_on": "有效期至",
    "available_qty": "当前可用库存",
    "unit_cost": "单位成本",
    "store_id": "门店编号",
    "region_code": "区域编码",
    "safety_cap": "安全库存上限",
}


def receipt_wait_id(proposal_id: UUID) -> UUID:
    return uuid5(proposal_id, "ontology-source-receipt")


def proposal_view(row: RowMapping) -> ActionProposal:
    versions = {"version", "staged_source_version", "current_source_version"}
    return ActionProposal.model_validate({
        key: str(row[key]) if key in versions else row[key] for key in ActionProposal.model_fields
    })


def _has_object_scope(row: RowMapping, stores: set[UUID], legal: set[UUID]) -> bool:
    return (
        (row["store_scope_id"] is None or row["store_scope_id"] in stores)
        and (row["legal_scope_id"] is None or row["legal_scope_id"] in legal)
    )


def _evaluate_field_visibility(
    definition: ObjectTypeDefinition, markings: list, roles: set[str],
) -> tuple[bool, list[str], list[str]]:
    if not all(
        allows(markings, "OBJECT", ref, roles)
        for ref in (definition.code, str(definition.object_type_id))
    ):
        return False, [], [field.field_name for field in definition.properties]
    visible: list[str] = []
    redacted: list[str] = []
    for field in definition.properties:
        refs = [f"{ref}.{field.field_name}" for ref in (definition.code, definition.object_type_id)]
        matching = [
            rule for rule in markings
            if rule.target_scope.value == "PROPERTY" and rule.target_ref in refs
        ]
        if not matching and field.sensitivity_level.value != "PUBLIC":
            redacted.append(field.field_name)
        elif all(allows(markings, "PROPERTY", ref, roles) for ref in refs):
            visible.append(field.field_name)
        elif any(rule.deny_policy.value == "DENY_403_TRUNCATE" for rule in matching):
            return False, [], [item.field_name for item in definition.properties]
        else:
            redacted.append(field.field_name)
    return True, visible, redacted


def _store_display_for_object(
    connection: Connection, context: TrustedExecutionContext,
    source_obj: RowMapping, markings: list, roles: set[str],
    stores: set[UUID], legal: set[UUID],
) -> tuple[str | None, list[str]]:
    links = table(connection, "source_link")
    objects = table(connection, "source_object")
    types = table(connection, "strong_object_type")
    link_types = table(connection, "strong_link_type")
    linked = connection.execute(
        select(
            objects.c.object_id, objects.c.store_scope_id, objects.c.legal_scope_id,
            objects.c.properties, types, link_types.c.code.label("link_code"),
            link_types.c.link_type_id,
        )
        .select_from(
            links.join(
                objects,
                (links.c.environment_id == objects.c.environment_id)
                & (links.c.organization_id == objects.c.organization_id)
                & (links.c.source_object_id == objects.c.object_id)
                & (links.c.source_version == objects.c.source_version),
            ).join(
                types,
                (objects.c.environment_id == types.c.environment_id)
                & (objects.c.organization_id == types.c.organization_id)
                & (objects.c.object_type_id == types.c.object_type_id),
            ).join(
                link_types,
                (links.c.environment_id == link_types.c.environment_id)
                & (links.c.organization_id == link_types.c.organization_id)
                & (links.c.link_type_id == link_types.c.link_type_id),
            )
        )
        .where(
            *scoped(links, context),
            links.c.target_object_id == source_obj["object_id"],
            links.c.target_version == source_obj["source_version"],
            types.c.code == "Store",
        )
        .limit(1)
    ).mappings().one_or_none()
    if linked is not None:
        link_allowed = all(
            allows(markings, "LINK", ref, roles)
            for ref in (linked["link_code"], str(linked["link_type_id"]))
        )
        store_def = ObjectTypeDefinition.model_validate(
            definition_view("types", linked).model_dump()
        )
        obj_allowed, store_visible, _ = _evaluate_field_visibility(store_def, markings, roles)
        if link_allowed and obj_allowed and _has_object_scope(linked, stores, legal):
            props = linked["properties"] or {}
            label_parts = [
                str(props[key]) for key in ("name", "store_name", "region_code", "store_id")
                if key in store_visible and key in props and props[key] is not None
            ]
            if label_parts:
                return " · ".join(label_parts), []
            return str(linked["object_id"]), ["门店名称"]
    if source_obj["store_scope_id"] is not None:
        return f"门店范围 {source_obj['store_scope_id']}", ["门店名称"]
    return None, ["门店信息"]


def _sanitize_parameters(
    value: object, redacted_keys: set[str], *, restrict_all: bool = False,
) -> object:
    if isinstance(value, dict):
        sanitized: dict[str, object] = {}
        for key, item in value.items():
            if restrict_all and key != "reason":
                sanitized[key] = "[已按权限脱敏]"
            elif key in redacted_keys:
                sanitized[key] = "[已按权限脱敏]"
            else:
                sanitized[key] = _sanitize_parameters(item, redacted_keys, restrict_all=False)
        return sanitized
    if isinstance(value, list):
        return [
            _sanitize_parameters(item, redacted_keys, restrict_all=restrict_all)
            for item in value
        ]
    return value


def proposal_business_summary(
    connection: Connection, context: TrustedExecutionContext, row: RowMapping,
) -> tuple[dict[str, object], dict[str, object]]:
    action_code = str(row["action_type_ref"])
    missing_fields: list[str] = []
    presentation = ACTION_PRESENTATIONS.get(action_code)
    if presentation is None:
        missing_fields.append("动作业务名称")
        action_label = action_code
        approve_button_label = f"批准执行 {action_code}"
        expected_impact = f"批准后将经 CP03 执行动作 {action_code} 并等待源系统回执。"
    else:
        action_label = presentation["action_label"]
        approve_button_label = presentation["approve_button_label"]
        expected_impact = presentation["expected_impact"]

    actions = table(connection, "action_type_definition")
    action_row = connection.execute(
        select(actions)
        .where(*scoped(actions, context), actions.c.code == action_code)
        .order_by(actions.c.version.desc())
        .limit(1)
    ).mappings().one_or_none()

    objects = table(connection, "source_object")
    source_obj = connection.execute(
        select(objects)
        .where(
            *scoped(objects, context),
            objects.c.object_id == row["target_object_id"],
            objects.c.source_version == row["staged_source_version"],
        )
        .limit(1)
    ).mappings().one_or_none()
    if source_obj is None:
        source_obj = connection.execute(
            select(objects)
            .where(
                *scoped(objects, context),
                objects.c.object_id == row["target_object_id"],
                objects.c.valid_until.is_(None),
            )
            .limit(1)
        ).mappings().one_or_none()

    object_type_id = (
        source_obj["object_type_id"] if source_obj is not None
        else (action_row["target_object_type_id"] if action_row is not None else None)
    )
    types = table(connection, "strong_object_type")
    type_row = (
        connection.execute(
            select(types).where(
                *scoped(types, context), types.c.object_type_id == object_type_id,
            ).limit(1)
        ).mappings().one_or_none()
        if object_type_id is not None else None
    )
    object_def = (
        ObjectTypeDefinition.model_validate(definition_view("types", type_row).model_dump())
        if type_row is not None else None
    )
    object_type_code = object_def.code if object_def is not None else None
    object_type_name = object_def.name if object_def is not None else None
    if object_type_name is None:
        missing_fields.append("对象类型名称")

    parameters = dict(row["parameters"]) if isinstance(row["parameters"], dict) else {}
    raw_qty = parameters.get("quantity", parameters.get("qty"))
    raw_unit = parameters.get("unit")
    quantity = (
        str(raw_qty)
        if isinstance(raw_qty, (int, float, str)) and str(raw_qty).strip()
        else None
    )
    unit = str(raw_unit).strip() if isinstance(raw_unit, str) and raw_unit.strip() else None
    if quantity is not None and unit is None:
        missing_fields.append("数量单位")

    roles, stores, legal = roles_and_scopes(connection, context)
    markings = SecurityMarkings.read_rules(connection, context)

    visible_fields: list[dict[str, object]] = []
    redacted_fields: list[str] = []
    store_display: str | None = None
    batch_display = str(row["target_object_id"])

    if source_obj is None and object_def is None:
        object_access = "MISSING"
        missing_fields.extend(["源对象记录", "对象类型定义"])
        sanitized_params = _sanitize_parameters(parameters, set(), restrict_all=True)
    elif source_obj is None:
        object_access = "MISSING"
        missing_fields.append("源对象记录")
        assert object_def is not None
        allowed_obj, _, redacted = _evaluate_field_visibility(object_def, markings, roles)
        redacted_fields = (
            [prop.field_name for prop in object_def.properties]
            if not allowed_obj else redacted
        )
        sanitized_params = _sanitize_parameters(
            parameters, set(redacted), restrict_all=not allowed_obj,
        )
    elif object_def is None:
        object_access = "MISSING"
        missing_fields.append("对象类型定义")
        sanitized_params = _sanitize_parameters(parameters, set(), restrict_all=True)
    else:
        allowed_obj, visible, redacted = _evaluate_field_visibility(object_def, markings, roles)
        if not allowed_obj or not _has_object_scope(source_obj, stores, legal):
            object_access = "RESTRICTED"
            redacted_fields = [prop.field_name for prop in object_def.properties]
            sanitized_params = _sanitize_parameters(parameters, set(), restrict_all=True)
        else:
            object_access = "AVAILABLE"
            redacted_fields = redacted
            props = source_obj["properties"] or {}
            for prop in object_def.properties:
                if prop.field_name in visible and prop.field_name in props:
                    visible_fields.append({
                        "field": prop.field_name,
                        "label": FIELD_LABELS.get(prop.field_name, prop.field_name),
                        "value": str(props[prop.field_name]),
                        "unit": None if prop.unit == "-" else prop.unit,
                    })
            if "product_code" in visible and props.get("product_code"):
                batch_display = f"{props['product_code']} · {row['target_object_id']}"
            store_display, store_missing = _store_display_for_object(
                connection, context, source_obj, markings, roles, stores, legal,
            )
            missing_fields.extend(store_missing)
            sanitized_params = _sanitize_parameters(parameters, set(redacted_fields))

    if object_access == "AVAILABLE" and quantity is not None:
        scope_description = f"暂扣数量 {quantity}{f' {unit}' if unit else ''}"
    elif object_access == "AVAILABLE":
        scope_description = "按提案范围暂扣此批次（提案参数未指定部分数量）"
    elif object_access == "RESTRICTED":
        scope_description = "当前岗位无权读取目标对象明细，仅可核对提案标识"
    else:
        scope_description = "目标对象记录不可用，请核对技术详情中的对象标识"

    dedup_missing = list(dict.fromkeys(missing_fields))
    summary: dict[str, object] = {
        "action_code": action_code,
        "action_label": action_label,
        "approve_button_label": approve_button_label,
        "object_type_code": object_type_code,
        "object_type_name": object_type_name,
        "target_object_id": str(row["target_object_id"]),
        "store_display": store_display,
        "batch_display": batch_display,
        "scope_description": scope_description,
        "quantity": quantity if object_access == "AVAILABLE" else None,
        "unit": unit if object_access == "AVAILABLE" and quantity is not None else None,
        "visible_fields": visible_fields,
        "redacted_fields": redacted_fields,
        "missing_fields": dedup_missing,
        "expected_impact": expected_impact,
        "object_access": object_access,
    }
    return summary, sanitized_params


def publish_proposal(connection: Connection, runs: "RunService", scope: RunScope,
                     proposal: ActionProposal) -> None:
    result = uuid5(proposal.proposal_id, f"ontology-proposal/{proposal.version}")
    current = StageOntologyActionOutput(
        proposal_id=proposal.proposal_id, state=proposal.state,
        staged_source_version=proposal.staged_source_version, business_key=proposal.business_key,
    )
    runs.results.schema_versions.setdefault(STAGE_SCHEMA, "1.8.0")
    runs.results.save(connection, scope, result_ref=result, resource_type="action",
                      object_id=proposal.proposal_id, version=int(proposal.version),
                      schema_id=STAGE_SCHEMA, schema_version="1.8.0",
                      content=current.model_dump(mode="json"))
    runs.stream.publish(connection, scope, "action.updated", result_ref=result)


def _rule(connection: Connection, context: TrustedExecutionContext, publication: ActionPublication,
          source_id: UUID) -> ActionDefinition:
    record = connection.scalar(text("""
        SELECT definition FROM ontology.rule_definition WHERE environment_id = :environment
          AND organization_id = :organization AND rule_id = :rule_id
          AND status IN ('Ready', 'Published')
          AND validation_state = 'PASSED' AND kind = 'ACTION'
    """), {"environment": str(context.environment_id), "organization": str(context.organization_id),
            "rule_id": str(publication.definition_version)})
    if record is None or publication.source_system_id != source_id:
        raise OntologyFailure(
            422, "ONTOLOGY_PRECONDITION_MISSING", "执行节点缺少当前来源的已发布动作规则",
        )
    definition = ActionDefinition.model_validate(record)
    if definition.source_id != source_id or not current_action_dependencies(connection, {
        "environment": str(context.environment_id), "organization": str(context.organization_id),
    }, definition):
        raise OntologyFailure(
            422, "ONTOLOGY_PRECONDITION_MISSING", "动作规则的当前工具或数据源不可用",
        )
    return definition


def _approver(connection: Connection, context: TrustedExecutionContext, policy_ref: UUID) -> UUID:
    principals = connection.execute(text("""
        SELECT DISTINCT grant_row.principal_id FROM identity.resource_grant grant_row
        JOIN identity.principal principal USING (environment_id, principal_id)
        WHERE grant_row.environment_id = :environment_id
          AND grant_row.organization_id = :organization_id
          AND grant_row.resource_id = :policy AND grant_row.action = 'action.approve'
          AND grant_row.purpose = :purpose AND grant_row.revoked_at IS NULL
          AND statement_timestamp() >= grant_row.valid_from
          AND statement_timestamp() < grant_row.valid_until
          AND principal.kind = 'EMPLOYEE' AND principal.enabled
        LIMIT 2
    """), {
        **scope_values(context), "policy": policy_ref, "purpose": context.purpose,
    }).scalars().all()
    if len(principals) != 1:
        raise OntologyFailure(
            422, "ONTOLOGY_APPROVER_UNAVAILABLE", "原审批规则需要唯一有效的审批人",
        )
    return principals[0]


def stage_proposal(connection: Connection, runs: "RunService", context: TrustedExecutionContext,
                   lease: JobLease, body: StageOntologyActionInput) -> StageOntologyActionOutput:
    if (context.action, context.resource_id) != ("action.stage", body.target_object_id):
        raise security_denied()
    scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
    if (scope.environment_id, scope.organization_id) != (
        context.environment_id, context.organization_id,
    ):
        raise security_denied()
    runs.verify_lease_in_transaction(connection, lease, lease.run_version)
    run = runs.stream.locked_run(connection, scope)
    if (run["initiator_id"], run["purpose"]) != (context.initiator_id, context.purpose):
        raise security_denied()
    lock_graph(connection, context)
    node_key = connection.scalar(text("""
        SELECT node_key FROM runtime.step WHERE environment_id = :environment_id
          AND organization_id = :organization_id AND run_id = :run_id AND step_id = :step_id
    """), {**scope.parameters(), "step_id": lease.step_id})
    node = next(node for node in run["admission"]["nodes"] if node["node_key"] == node_key)
    if node.get("action") is None or node["complete_when_wait_resolved"]:
        raise OntologyFailure(422, "ONTOLOGY_ACTION_UNBOUND", "当前执行节点缺少写回规则或恢复步骤")
    publication = ActionPublication(**{key: UUID(value) for key, value in node["action"].items()})
    current = read_source_version(connection, context, body.target_object_id, lock=True)
    roles, stores, legal = roles_and_scopes(connection, context)
    _scope_guard(current, stores, legal)
    types = table(connection, "strong_object_type")
    type_code = connection.scalar(select(types.c.code).where(
        *scoped(types, context), types.c.object_type_id == current["object_type_id"],
        types.c.status == "Published",
    ))
    markings = SecurityMarkings.read_rules(connection, context)
    if type_code is None or not all(allows(markings, "OBJECT", ref, roles)
                                   for ref in (type_code, str(current["object_type_id"]))):
        raise security_denied()
    if str(current["source_version"]) != body.expected_version:
        raise OntologyFailure(409, "ONTOLOGY_VERSION_CONFLICT", "当前对象版本已更新，需要重新暂存")
    rule = _rule(connection, context, publication, current["source_id"])
    actions = table(connection, "action_type_definition")
    action = connection.execute(select(actions).where(
        *scoped(actions, context), actions.c.code == body.action_type_ref,
        actions.c.status == "Published",
        actions.c.target_object_type_id == current["object_type_id"], actions.c.requires_approval,
    )).mappings().one_or_none()
    if action is None:
        raise OntologyFailure(422, "ONTOLOGY_ACTION_UNBOUND", "对象缺少匹配的已发布动作定义")
    if not Draft202012Validator(action["input_schema"]).is_valid(body.parameters):
        raise OntologyFailure(422, "ONTOLOGY_ACTION_PARAMETERS_INVALID", "动作参数不符合已发布定义")
    runs.results.registry.validate_reference(rule.parameter_schema_ref, body.parameters)
    objects = table(connection, "source_object")
    properties = connection.scalar(select(objects.c.properties).where(
        *scoped(objects, context), objects.c.object_id == body.target_object_id,
        objects.c.source_version == current["source_version"],
    ))
    runs.results.registry.validate_reference(rule.current_state_schema_ref, properties)
    principal = _approver(connection, context, rule.approval_policy_ref)
    digest = parameter_digest(body.parameters)
    business_key = parameter_digest({
        "source_id": str(current["source_id"]), "action_type_ref": body.action_type_ref,
        "target_object_id": str(body.target_object_id), "source_version": body.expected_version,
        "parameter_digest": digest,
    })
    relation = table(connection, "action_proposal")
    prior = connection.execute(select(relation).where(
        *scoped(relation, context), relation.c.business_key == business_key,
    )).mappings().one_or_none()
    if prior is not None:
        if (prior["run_id"], prior["step_id"]) != (scope.run_id, lease.step_id):
            raise OntologyFailure(409, "ONTOLOGY_ACTION_ALREADY_STAGED", "同一业务请求已有原提案")
        return StageOntologyActionOutput(
            proposal_id=prior["proposal_id"], state=ActionProposalState(prior["state"]),
            staged_source_version=body.expected_version, business_key=business_key,
        )
    proposal_id, wait_id = uuid4(), uuid4()
    expires = run["deadline_at"]
    question = Question(question_type=QuestionType.CONFIRM_ACTION, prompt_text=body.reason,
                        object_ref=lease.run_id, parameter_hash=digest, expires_at=expires)
    wait = WaitResult(
        schema_version="1.0.0", environment_id=scope.environment_id,
        organization_id=scope.organization_id,
        run_id=scope.run_id, step_id=lease.step_id, wait_id=wait_id, version="1", kind=Kind.HUMAN,
        status=RunWaitStatus.Pending, object_id=scope.run_id, object_version=body.expected_version,
        parameter_hash=digest, responsible_principal_id=principal,
        responsible_role=None, expires_at=expires,
        wake_condition_ref=WAIT_CONDITION, question=question, answer_schema=None,
        source_ref=f"ontology-proposal/{proposal_id}", decision_ref=None,
        resolution_ref=None, evidence_refs=[],
    )
    runs.persist_waits_in_transaction(connection, lease, (wait,), lease.run_version)
    stored = connection.execute(relation.insert().values(
        **scope.parameters(), proposal_id=proposal_id, step_id=lease.step_id,
        action_type_ref=body.action_type_ref, target_object_id=body.target_object_id,
        staged_source_version=int(body.expected_version),
        current_source_version=int(body.expected_version),
        business_key=business_key, params_digest=digest, parameters=body.parameters,
        precheck_status="Passed",
        state="ApprovalPending", approver_id=principal, wait_id=wait_id,
    ).returning(relation)).mappings().one()
    publish_proposal(connection, runs, scope, proposal_view(stored))
    return StageOntologyActionOutput(
        proposal_id=proposal_id, state=ActionProposalState.ApprovalPending,
        staged_source_version=body.expected_version, business_key=business_key,
    )


def approve_proposal(connection: Connection, runs: "RunService", context: TrustedExecutionContext,
                     scope: RunScope, wait: WaitResult, decision: WaitDecisionInput,
                     reason: str | None) -> str | None:
    if wait.wake_condition_ref != WAIT_CONDITION:
        return None
    if not isinstance(decision.decision, WaitDecision1):
        raise OntologyFailure(422, "ONTOLOGY_DECISION_INVALID", "动作提案需要明确的批准或退回决定")
    reject = decision.decision.kind is Kind1.REJECT
    if reject and (not reason or not reason.strip() or len(reason) > 2000):
        raise OntologyFailure(422, "ONTOLOGY_REJECTION_REASON_REQUIRED", "退回提案需要填写原因")
    lock_graph(connection, context)
    relation = table(connection, "action_proposal")
    conditions = [*scoped(relation, context), relation.c.run_id == scope.run_id,
                  relation.c.step_id == wait.step_id, relation.c.wait_id == wait.wait_id]
    row = connection.execute(select(relation).where(*conditions).with_for_update()).mappings().one()
    if ((row["state"], row["approver_id"], row["params_digest"]) != (
            "ApprovalPending", context.executor_id, wait.parameter_hash)):
        raise security_denied()
    version = row["current_source_version"]
    state = "Rejected"
    if not reject:
        current = read_source_version(connection, context, row["target_object_id"], lock=True)
        version = current["source_version"]
        state = "Approved" if version == row["staged_source_version"] else "Failed"
    updated = connection.execute(update(relation).where(*conditions).values(
        state=state, current_source_version=version, decision_reason=reason,
        version=row["version"] + 1, updated_at=datetime.now(UTC),
    ).returning(relation)).mappings().one()
    proposal = proposal_view(updated)
    if state == "Approved":
        source_wait = wait.model_copy(update={
            "wait_id": receipt_wait_id(proposal.proposal_id), "kind": Kind.EXTERNAL_RESULT,
            "source_ref": f"ontology-action/{proposal.proposal_id}", "question": None,
            "responsible_principal_id": None, "responsible_role": "CP03",
            "wake_condition_ref": "ontology-source-receipt",
        })
        runs._validate_wait(scope, wait.step_id, source_wait)
        runs._store_wait(connection, scope, runs.stream.locked_run(connection, scope), source_wait)
    elif state == "Failed":
        connection.execute(text("""
            UPDATE runtime.step SET status='Failed', version=version+1
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id AND step_id=:step_id
        """), {**scope.parameters(), "step_id": wait.step_id})
    publish_proposal(connection, runs, scope, proposal)
    return state


def settle_original(connection: Connection, runs: "RunService", scope: RunScope,
                    proposal: ActionProposal) -> None:
    if proposal.state not in {ActionProposalState.Verified, ActionProposalState.Failed}:
        return
    run = runs.stream.locked_run(connection, scope)
    if run["status"] in TERMINAL_STATES:
        return
    values = {**scope.parameters(), "step_id": proposal.step_id,
              "wait_id": receipt_wait_id(proposal.proposal_id)}
    waiting = connection.execute(text("""
        SELECT document FROM runtime.wait WHERE environment_id=:environment_id
          AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id
          AND wait_id=:wait_id AND kind='EXTERNAL_RESULT' AND status='Pending' FOR UPDATE
    """), values).scalar_one()
    status = "Succeeded" if proposal.state is ActionProposalState.Verified else "Failed"
    receipt = str(proposal.cp03_action_id or proposal.proposal_id)
    document = WaitResult.model_validate(waiting).model_dump(mode="json") | {
        "status": "Resolved", "version": str(int(waiting["version"]) + 1),
        "resolution_ref": receipt, "evidence_refs": [receipt],
    }
    runs.results.registry.validate_reference(
        "urn:senly:lld:runtime:1.0.0#/$defs/WaitResult", document,
    )
    connection.execute(text("""
        UPDATE runtime.wait SET status='Resolved', version=version+1, document=:document,
            decision_document=:source_result, resolved_at=statement_timestamp()
        WHERE environment_id=:environment_id AND organization_id=:organization_id
          AND run_id=:run_id AND step_id=:step_id AND wait_id=:wait_id
    """).bindparams(bindparam("document", type_=JSONB), bindparam("source_result", type_=JSONB)),
        values | {
            "document": document,
            "source_result": {"outcome": "Succeeded" if status == "Succeeded" else "NotExecuted"},
        })
    version = connection.execute(text("""
        UPDATE runtime.step SET status=:status, version=version+1
        WHERE environment_id=:environment_id AND organization_id=:organization_id
          AND run_id=:run_id AND step_id=:step_id RETURNING version
    """), values | {"status": status}).scalar_one()
    error = None
    if status == "Succeeded":
        result_id = uuid5(proposal.proposal_id, "ontology-action-result")
        outcome = StageOntologyActionOutput(
            proposal_id=proposal.proposal_id, state=proposal.state,
            staged_source_version=proposal.staged_source_version,
            business_key=proposal.business_key,
        )
        runs.results.schema_versions.setdefault(STAGE_SCHEMA, "1.8.0")
        runs.results.save(connection, scope, result_ref=result_id, resource_type="step_output",
                          object_id=proposal.step_id, version=version, schema_id=STAGE_SCHEMA,
                          schema_version="1.8.0", content=outcome.model_dump(mode="json"))
        connection.execute(text("""
            UPDATE runtime.step SET result_ref=:result_id WHERE environment_id=:environment_id
              AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id
        """), values | {"result_id": result_id})
        runs._schedule(connection, scope, run["admission"])
    else:
        error = ErrorEnvelope(code="ONTOLOGY_ACTION_FAILED", request_id=uuid4(),
                              message="动作写回未通过核验",
                              recovery_action=RecoveryAction.READ_CURRENT,
                              retryable=False, related_refs=[str(proposal.proposal_id)])
    runs._publish_step(connection, scope, proposal.step_id, error)
    runs._settle(connection, scope, source_not_executed=status == "Failed")
