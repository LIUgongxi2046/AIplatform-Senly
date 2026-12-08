import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from typing import Any, Protocol, cast, runtime_checkable
from uuid import UUID, uuid4, uuid5

from pydantic import TypeAdapter
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.content.run_originals import RunOriginalPolicy, RunOriginals
from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionInput, WaitDecisionResult
from senly.contracts.governance_upgrade_models import HookDecision, HookMountPoint
from senly.contracts.models import (
    Authority,
    BusinessState,
    CreateRunRequest,
    ErrorEnvelope,
    OriginalWriteView,
    RecoveryAction,
    RunSnapshot,
    RunState,
    RunView,
)
from senly.contracts.runtime_models import Kind as WaitKind
from senly.contracts.runtime_models import Question, QuestionType, RunWaitStatus, WaitResult
from senly.harness.hooks import Facts
from senly.harness.runtime import ProfilePin, RuntimeHarness
from senly.identity.models import TrustedExecutionContext
from senly.plugins.runtime import PluginRuntimeGate
from senly.quality.receipts import verify_evaluation_completion

from .admission import (
    PUBLISHED_WORKFLOW_QUEUE,
    SCHEMA_DEBUG_NODE,
    SCHEMA_DEBUG_QUEUE,
    SCHEMA_DEBUG_REPORT,
    SCHEMA_DEBUG_REVIEW_QUEUE,
    SCHEMA_DEBUG_RULE,
    SCHEMA_DEBUG_VARIABLES,
    Admission,
    EffectAuthority,
    ManifestProvider,
    NodeDefinition,
    TransactionalCompletionProvider,
    TransactionalManifestProvider,
)
from .errors import IdempotencyConflict, VersionConflict
from .human_approval import APPROVAL_COMPLETION, APPROVAL_RECEIPT, verify_approval_completion
from .lifecycle import ALLOWED_TRANSITIONS, TERMINAL_STATES, RunFacts, reduce_run
from .messages import MessageWriter
from .queue import JobLease, RuntimeQueue
from .results import RunScope, set_scope
from .stream import StreamStore
from .trigger_events import (
    TriggerPublication,
    TriggerRunEvent,
    authenticated_trigger_event,
    read_run_trigger_event,
)
from .workflow_debug import WORKFLOW_DEBUG_OUTPUT, WorkflowRoute

CONTINUABLE_STATES = frozenset({"Failed", "Expired", "Cancelled"})
EVALUATION_QUEUE = "quality-evaluation"
EVALUATION_INPUT_SCHEMA = "urn:senly:lld:core:1.0.0#/$defs/StartEvaluationInput"
EVALUATION_COMPLETION = "urn:senly:runtime:quality-evaluation:1.0.0"


def request_digest(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


@dataclass(frozen=True)
class ExternalResolution:
    event_id: UUID
    source_ref: str
    resolution_ref: str
    object_version: str
    parameter_hash: str
    outcome: str
    postconditions_verified: bool
    result_ref: UUID | None = None
    safe_retry_approval_ref: UUID | None = None


@dataclass(frozen=True)
class OriginalWriteReceipt:
    resolution: ExternalResolution
    record_result: Callable[[Connection], None]


@dataclass(frozen=True)
class PublishedContinuation:
    resume: dict[str, Any]
    shared_content_ref: str | None
    store_origin: Callable[[Connection, RunScope], None]

    def admission(self, original: dict[str, Any]) -> dict[str, Any]:
        published = original["published_workflow"]
        return {
            **original,
            "published_workflow": {
                **published, "workflow": {
                    **published["workflow"], "resume": self.resume,
                    "shared_content_ref": self.shared_content_ref,
                },
            },
        }


type DebugContinuationStart = Callable[[Connection, RunScope, RunView], RunView]
type DebugContinuationGuard = Callable[[Connection, RunScope, dict[str, Any]], None]


@runtime_checkable
class OriginalWriteSource(Protocol):
    def query_original(self, wait: WaitResult) -> ExternalResolution | None: ...


def check_reconciliation_replay(stored: dict[str, Any], current: dict[str, str] | None) -> None:
    previous = stored.get("reconciliation")
    if (
        previous is not None
        and current is not None
        and (previous["principal_id"], previous["key"]) == (current["principal_id"], current["key"])
        and previous["digest"] != current["digest"]
    ):
        raise IdempotencyConflict("原核查请求已登记不同处理依据或版本")


class RunService:
    def __init__(
        self,
        stream: StreamStore,
        manifests: ManifestProvider,
        *,
        mode: str,
        effects: EffectAuthority | None = None,
        originals: RunOriginals | None = None,
    ) -> None:
        if mode not in {"SIMULATED", "PRODUCTION"}:
            raise ValueError("运行环境模式无效")
        if mode == "PRODUCTION" and manifests.mode == "SIMULATED":
            raise ValueError("生产运行不能使用模拟发布服务")
        if mode == "PRODUCTION" and effects is not None and effects.mode == "SIMULATED":
            raise ValueError("生产运行不能使用模拟动作权威")
        self.stream = stream
        self.engine = stream.engine
        self.results = stream.results
        self.results.registry.require_schema_references((APPROVAL_RECEIPT,))
        self.results.schema_versions[APPROVAL_RECEIPT] = "1.0.0"
        self.manifests = manifests
        self.mode = mode
        self.effects = effects
        self.originals = originals
        self.harness: RuntimeHarness | None = None
        self.plugins: PluginRuntimeGate | None = None

    def _scope(self, context: TrustedExecutionContext, run_id: UUID, action: str) -> RunScope:
        if context.resource_id != run_id or context.action != action:
            raise PermissionError("当前执行上下文不包含所需Run权限")
        return RunScope(context.environment_id, context.organization_id, run_id)

    def get(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        *,
        revalidate: Callable[[Connection], None] | None = None,
    ) -> RunSnapshot:
        scope = self._scope(context, run_id, "run.read")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            return self.stream.snapshot(connection, scope)

    def list_ids(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        filters: dict[str, Any],
        limit: int,
        as_of: datetime,
        before_created: datetime | None = None,
        before_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        if context.action != "run.read" or not 1 <= limit <= 100:
            raise PermissionError("当前任务列表范围或分页参数无效")
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            rows = (
                connection.execute(
                    text(
                        "SELECT run_id,created_at FROM runtime.run "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=ANY(:visible_ids) "
                        "AND created_at<=:as_of AND (CAST(:before_created AS timestamptz) IS NULL "
                        "OR (created_at,run_id)<(:before_created,:before_id)) "
                        "AND (CAST(:execution_state AS text) IS NULL OR status=:execution_state) "
                        "AND (CAST(:application_id AS uuid) IS NULL "
                        "OR application_id=:application_id) "
                        "AND (CAST(:parent_run_id AS uuid) IS NULL "
                        "OR parent_run_id=:parent_run_id) "
                        "AND (CAST(:project_id AS text) IS NULL "
                        "OR admission->>'project_id'=:project_id) "
                        "AND (CAST(:purpose AS text) IS NULL OR purpose=:purpose) "
                        "AND (CAST(:search AS text) IS NULL "
                        "OR run_id::text ILIKE '%'||:search||'%' "
                        "OR purpose ILIKE '%'||:search||'%') "
                        "AND (CAST(:created_after AS timestamptz) IS NULL "
                        "OR created_at>:created_after) "
                        "ORDER BY created_at DESC,run_id DESC LIMIT :limit"
                    ),
                    {
                        **scope.parameters(),
                        **filters,
                        "visible_ids": visible_ids,
                        "as_of": as_of,
                        "before_created": before_created,
                        "before_id": before_id,
                        "limit": limit + 1,
                    },
                )
                .mappings()
                .all()
            )
            return [dict(row) for row in rows]

    def create(
        self,
        context: TrustedExecutionContext,
        request: CreateRunRequest,
        key: str,
        resume_context: TrustedExecutionContext | None = None,
        parent_context: TrustedExecutionContext | None = None,
        *,
        connection: Connection | None = None,
        revalidate: Callable[[Connection], None] | None = None,
        trigger_admission: Admission | None = None,
    ) -> RunView:
        if connection is not None and not connection.in_transaction():
            raise ValueError("创建任务需要调用方当前事务")
        if not 1 <= len(key) <= 128:
            raise ValueError("请求幂等键长度无效")
        event_id = request.input.source_event_id
        run_id = uuid4()
        if event_id is not None or trigger_admission is not None:
            if connection is None or event_id is None or trigger_admission is None:
                raise PermissionError("原触发事件只能由已认证来源创建 Run")
            set_scope(connection, RunScope(context.environment_id, context.organization_id, run_id))
            if (trigger_admission.application_id, trigger_admission.manifest_id) != (
                request.application_id, request.manifest_id,
            ):
                raise PermissionError("已认证事件与原发布不一致")
            run_id = authenticated_trigger_event(
                connection, context, request, trigger_admission.trigger,
            ).run_id
            admission = trigger_admission
        elif isinstance(self.manifests, TransactionalManifestProvider):
            if connection is None:
                raise ValueError("当前发布需要调用方事务完成资源准入")
            admission = self.manifests.admit_in_transaction(connection, context, request)
        else:
            admission = self.manifests.admit(context, request)
        return self._persist_run(
            context, request, run_id, key, admission.document(),
            admission.business_state.model_dump(mode="json"), resume_context, parent_context,
            connection=connection, revalidate=revalidate,
        )

    def submit(
        self,
        context: TrustedExecutionContext,
        request: CreateRunRequest,
        key: str,
        resume_context: TrustedExecutionContext | None,
        parent_context: TrustedExecutionContext | None,
        *,
        revalidate: Callable[[Connection], None],
    ) -> RunView:
        with self.engine.begin() as connection:
            run = self.create(
                context, request, key, resume_context, parent_context,
                connection=connection, revalidate=revalidate,
            )
            if run.execution_state is not RunState.Created:
                return run
            scope = RunScope(run.environment_id, run.organization_id, run.run_id)
            current = self.stream.locked_run(connection, scope)
            if current["status"] != RunState.Created.value:
                return self.stream.snapshot(connection, scope).run
            return self.activate(scope, current["version"], authorized=True, connection=connection)

    def _persist_run(
        self,
        context: TrustedExecutionContext,
        request: CreateRunRequest,
        run_id: UUID,
        key: str,
        admission_document: dict[str, Any],
        business_state: dict[str, Any],
        resume_context: TrustedExecutionContext | None,
        parent_context: TrustedExecutionContext | None = None,
        *,
        connection: Connection | None = None,
        revalidate: Callable[[Connection], None] | None = None,
        default_session_id: UUID | None = None,
        published_continuation: PublishedContinuation | None = None,
    ) -> RunView:
        self.results.registry.decode_run_request(
            request.model_dump(mode="json", exclude_unset=True),
            input_schema_ref=admission_document["input_schema_ref"],
        )
        if context.purpose != request.purpose:
            raise PermissionError("当前授权用途与任务用途不一致")
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        digest = request_digest(request.model_dump(mode="json"))
        values = {
            **scope.parameters(),
            "initiator": context.initiator_id,
            "executor": context.executor_id,
            "application": request.application_id,
            "manifest": request.manifest_id,
            "key": key,
            "digest": digest,
            "deadline": request.deadline_at,
            "session": request.session_id or default_session_id,
            "parent": request.parent_run_id,
            "purpose": request.purpose,
            "input": request.input.model_dump(mode="json"),
            "admission": admission_document,
            "business": business_state,
            "resumed": request.resumed_from_run_id,
        }
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            nodes = admission_document["nodes"]
            if request.input.resource_ids and any("agent_tools" in node for node in nodes):
                if self.originals is None or "original_policy" not in admission_document:
                    raise PermissionError("当前 Agent 发布缺少原件准入政策和读取服务")
                policy = RunOriginalPolicy.model_validate(admission_document["original_policy"])
                originals = self.originals.resolve(
                    connection, context, policy, request.input.resource_ids,
                )
                admission_document["original_inputs"] = [
                    item.binding.model_dump(mode="json") for item in originals
                ]
            created = connection.execute(
                text(
                    "INSERT INTO runtime.run(environment_id,organization_id,run_id,initiator_id,"
                    "executor_id,application_id,manifest_id,client_key,request_hash,status,"
                    "deadline_at,session_id,parent_run_id,purpose,input,admission,business_state,"
                    "resumed_from_run_id) VALUES(:environment_id,:organization_id,:run_id,"
                    ":initiator,:executor,:application,"
                    ":manifest,:key,:digest,'Created',:deadline,:session,:parent,:purpose,:input,"
                    ":admission,:business,:resumed) ON CONFLICT DO NOTHING RETURNING run_id"
                ).bindparams(
                    bindparam("input", type_=JSONB),
                    bindparam("admission", type_=JSONB),
                    bindparam("business", type_=JSONB),
                ),
                values,
            ).scalar_one_or_none()
            if created is None:
                previous = (
                    connection.execute(
                        text(
                            "SELECT run_id,request_hash FROM runtime.run "
                            "WHERE environment_id=:environment_id "
                            "AND organization_id=:organization_id AND initiator_id=:initiator "
                            "AND application_id=:application AND client_key=:key"
                        ),
                        values,
                    )
                    .mappings()
                    .one()
                )
                if previous["request_hash"] != digest:
                    raise IdempotencyConflict("相同幂等键对应不同任务输入")
                previous_scope = RunScope(
                    scope.environment_id, scope.organization_id, previous["run_id"]
                )
                return self.stream.snapshot(connection, previous_scope).run
            if request.parent_run_id is not None:
                if parent_context is None:
                    raise PermissionError("父任务关联需要当前资源授权")
                parent_scope = self._scope(parent_context, request.parent_run_id, "run.read")
                if parent_context.executor_id != context.executor_id or (
                    parent_scope.environment_id,
                    parent_scope.organization_id,
                ) != (scope.environment_id, scope.organization_id):
                    raise PermissionError("父任务授权与当前主体或范围不一致")
                parent = self.stream.locked_run(connection, parent_scope)
                if parent["initiator_id"] != context.initiator_id:
                    raise PermissionError("父任务不属于当前获准发起范围")
            completed_keys: set[str] = set()
            if request.resumed_from_run_id is not None:
                if resume_context is None:
                    raise PermissionError("关联继续执行需要原任务当前授权")
                original_scope = self._scope(
                    resume_context, request.resumed_from_run_id, "run.read"
                )
                if resume_context.executor_id != context.executor_id:
                    raise PermissionError("关联继续执行授权与当前操作者不一致")
                if (original_scope.environment_id, original_scope.organization_id) != (
                    scope.environment_id,
                    scope.organization_id,
                ):
                    raise PermissionError("关联任务超出当前范围")
                original = self.stream.locked_run(connection, original_scope)
                if (original["application_id"], original["manifest_id"]) != (
                    request.application_id,
                    request.manifest_id,
                ):
                    raise PermissionError("关联继续执行需要原任务固定的应用及发布版本")
                expected_admission = original["admission"].copy()
                expected_admission.pop("harness_profile", None)
                expected_admission.pop("plugin_pins", None)
                if published_continuation is not None:
                    expected_admission = published_continuation.admission(expected_admission)
                if expected_admission != admission_document:
                    raise PermissionError("原发布版本的执行配置已经变化")
                if original["input"].get("source_event_id") is not None and (
                    original["input"] != values["input"]
                ):
                    raise PermissionError("继续执行需要沿用已认证的原触发事件输入")
                if original["status"] not in CONTINUABLE_STATES or (
                    original["initiator_id"] != context.initiator_id
                ):
                    raise PermissionError("原任务状态或发起归属不满足关联继续执行")
                completed_keys = set(
                    connection.execute(
                        text(
                            "SELECT node_key FROM runtime.step "
                            "WHERE environment_id=:environment_id "
                            "AND organization_id=:organization_id AND run_id=:run_id "
                            "AND status IN ('Succeeded','Skipped')"
                        ),
                        original_scope.parameters(),
                    ).scalars()
                )
                completed_keys.update(self._verified_late_effects(connection, original_scope))
            entry_step_id = None
            for node in nodes:
                node_key = node["node_key"]
                if node["dependencies"] and node_key not in completed_keys:
                    continue
                step_id = uuid4()
                if entry_step_id is None and node_key not in completed_keys:
                    entry_step_id = step_id
                connection.execute(
                    text(
                        "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                        "node_key,activation_no,status) VALUES(:environment_id,:organization_id,"
                        ":run_id,"
                        ":step_id,:node_key,0,:status)"
                    ),
                    {
                        **scope.parameters(),
                        "step_id": step_id,
                        "node_key": node_key,
                        "status": "Skipped" if node_key in completed_keys else "Ready",
                    },
                )
            if self.plugins is not None:
                pins = self.plugins.pin(context, request.application_id, run_id)
                if pins:
                    admission_document = admission_document | {
                        "plugin_pins": [pin.model_dump(mode="json") for pin in pins],
                    }
                    self._save_governance_admission(connection, scope, admission_document)
            self.stream.initialize(connection, scope)
            self.stream.publish(connection, scope, "run.snapshot")
            for step_id in connection.execute(
                text(
                    "SELECT step_id FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id ORDER BY step_id"
                ),
                scope.parameters(),
            ).scalars():
                self._publish_step(connection, scope, step_id)
            if self.harness is not None and entry_step_id is not None:
                pin = self.harness.pin(connection, context, request.application_id, run_id)
                if pin is not None:
                    admission_document = admission_document | {
                        "harness_profile": pin.model_dump(mode="json"),
                    }
                    self._save_governance_admission(connection, scope, admission_document)
                    verdict = self.harness.record(
                        connection, scope, context, pin, entry_step_id,
                        HookMountPoint.InputAdmission, {"session": {"valid": True}},
                    )
                    run = self.stream.locked_run(connection, scope)
                    if verdict.decision is HookDecision.Deny:
                        self._set_state(connection, scope, run, "Rejected")
                    elif verdict.decision is HookDecision.Ask:
                        self._set_state(connection, scope, run, "Running")
                        self._harness_admission_wait(
                            connection, scope, entry_step_id, verdict.record_id, context,
                        )
            return self.stream.snapshot(connection, scope).run

    @staticmethod
    def _save_governance_admission(
        connection: Connection, scope: RunScope, admission: dict[str, Any],
    ) -> None:
        connection.execute(
            text("""
                UPDATE runtime.run SET admission=:admission
                WHERE (environment_id,organization_id,run_id) =
                    (:environment_id,:organization_id,:run_id)
            """).bindparams(bindparam("admission", type_=JSONB)),
            {**scope.parameters(), "admission": admission},
        )

    def check_plugin_run(
        self, context: TrustedExecutionContext, scope: RunScope,
        *, connection: Connection | None = None,
    ) -> None:
        if self.plugins is None:
            return
        if (context.environment_id, context.organization_id) != (
            scope.environment_id, scope.organization_id,
        ):
            raise PermissionError("插件运行主体与原范围不一致")
        with self.engine.begin() if connection is None else nullcontext(connection) as active:
            run = self.stream.locked_run(active, scope)
            self.plugins.check(context, scope.run_id, run["admission"].get("plugin_pins", []))

    @contextmanager
    def plugin_outbound(self, context: TrustedExecutionContext, scope: RunScope) -> Iterator[None]:
        if self.plugins is None:
            yield
            return
        if (context.environment_id, context.organization_id) != (
            scope.environment_id, scope.organization_id,
        ):
            raise PermissionError("插件运行主体与原范围不一致")
        with self.engine.begin() as connection:
            run = self.stream.locked_run(connection, scope)
            pins = run["admission"].get("plugin_pins", [])
        with self.plugins.outbound(context, scope.run_id, pins):
            yield

    def _harness_admission_wait(
        self, connection: Connection, scope: RunScope, step_id: UUID, record_id: UUID,
        context: TrustedExecutionContext,
    ) -> None:
        run = self.stream.locked_run(connection, scope)
        wait_id = uuid5(record_id, "harness-admission")
        parameter_hash = request_digest({
            "record_id": str(record_id), "request_hash": run["request_hash"],
        })
        wait = WaitResult(
            **scope.parameters(), schema_version="1.0.0", step_id=step_id, wait_id=wait_id,
            version="1", kind=WaitKind.HUMAN, status=RunWaitStatus.Pending, object_id=scope.run_id,
            object_version=str(run["version"]), parameter_hash=parameter_hash,
            responsible_principal_id=context.initiator_id, responsible_role=None,
            expires_at=run["deadline_at"], wake_condition_ref="harness-admission",
            question=Question(
                question_type=QuestionType.CONFIRM_ACTION, prompt_text="确认本次任务准入",
                object_ref=scope.run_id, parameter_hash=parameter_hash,
                expires_at=run["deadline_at"],
            ), answer_schema=None, source_ref=None, decision_ref=None, resolution_ref=None,
            evidence_refs=[],
        )
        self._validate_wait(scope, step_id, wait)
        self._store_wait(connection, scope, run, wait)
        connection.execute(text("""
            UPDATE runtime.step SET status='Waiting',version=version+1
            WHERE (environment_id,organization_id,run_id,step_id) =
                (:environment_id,:organization_id,:run_id,:step_id)
        """), {**scope.parameters(), "step_id": step_id})
        self._publish_step(connection, scope, step_id)
        self._set_state(connection, scope, run, "WaitingHuman")

    def guard_harness_step(
        self, connection: Connection, context: TrustedExecutionContext, lease: JobLease,
        point: HookMountPoint, facts: Facts,
    ) -> tuple[JobLease, RunView | None]:
        if self.harness is None:
            return lease, None
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        run = self.stream.locked_run(connection, scope)
        pinned = run["admission"].get("harness_profile")
        if pinned is None:
            return lease, None
        self.verify_lease_in_transaction(connection, lease, lease.run_version)
        result = self.harness.record(
            connection, scope, context, ProfilePin.model_validate(pinned),
            lease.step_id, point, facts,
        )
        current = self.stream.locked_run(connection, scope)
        lease = lease.model_copy(update={"run_version": current["version"]})
        if result.decision is HookDecision.Allow:
            return lease, None
        if result.decision is HookDecision.Deny:
            self.reject_leased_run_in_transaction(connection, lease, lease.run_version)
            return lease, self.stream.snapshot(connection, scope).run
        parameter_hash = request_digest({
            "point": point.value, "facts": facts, "policy_id": str(result.policy_id),
            "policy_version": result.policy_version,
        })
        wait_id = uuid5(lease.step_id, f"harness/{parameter_hash}")
        previous = connection.execute(text("""
            SELECT status FROM runtime.wait
            WHERE (environment_id,organization_id,run_id,step_id,wait_id) =
                (:environment_id,:organization_id,:run_id,:step_id,:wait_id)
        """), {**scope.parameters(), "step_id": lease.step_id, "wait_id": wait_id}
        ).scalar_one_or_none()
        if previous == "Resolved":
            return lease, None
        wait = WaitResult(
            **scope.parameters(), schema_version="1.0.0", step_id=lease.step_id, wait_id=wait_id,
            version="1", kind=WaitKind.HUMAN, status=RunWaitStatus.Pending, object_id=scope.run_id,
            object_version=str(lease.run_version), parameter_hash=parameter_hash,
            responsible_principal_id=context.initiator_id, responsible_role=None,
            expires_at=current["deadline_at"], wake_condition_ref="harness-step",
            question=Question(
                question_type=QuestionType.CONFIRM_ACTION, prompt_text="确认当前受控步骤",
                object_ref=scope.run_id, parameter_hash=parameter_hash,
                expires_at=current["deadline_at"],
            ), answer_schema=None, source_ref=None, decision_ref=None, resolution_ref=None,
            evidence_refs=[],
        )
        return lease, self.persist_waits_in_transaction(
            connection, lease, (wait,), lease.run_version,
        )

    def start_schema_debug_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        key: str, receipt: dict[str, Any], project_id: UUID,
        revalidate: Callable[[Connection], None], *,
        workflow_dependencies: dict[str, tuple[str, ...]] | None = None,
        review_node_id: str | None = None,
    ) -> RunView:
        if not connection.in_transaction() or not 1 <= len(key) <= 128:
            raise ValueError("调试任务需要当前事务和有效请求标识")
        if (
            (context.resource_id, context.action) != (request.application_id, "application.debug")
            or request.input.resource_ids
            or request.input.source_event_id is not None
            or request.parent_run_id is not None
            or request.resumed_from_run_id is not None
            or request.context_grant_id is not None
        ):
            raise PermissionError("当前调试仅允许当前应用内的调试任务")
        nodes = (NodeDefinition(SCHEMA_DEBUG_NODE, queue=SCHEMA_DEBUG_QUEUE),)
        if workflow_dependencies is not None:
            nodes = tuple(
                NodeDefinition(
                    node_id, dependencies,
                    queue=(
                        SCHEMA_DEBUG_REVIEW_QUEUE
                        if node_id == review_node_id else SCHEMA_DEBUG_QUEUE
                    ),
                )
                for node_id, dependencies in workflow_dependencies.items()
            )
        admission = Admission(
            request.application_id, request.manifest_id, SCHEMA_DEBUG_VARIABLES,
            SCHEMA_DEBUG_RULE, nodes,
            BusinessState(
                authority=Authority.NOT_APPLICABLE,
                object_id=None, state=None, version=None, evidence_refs=[],
                not_applicable_reason=(
                    "验证工作流节点结果" if workflow_dependencies else "验证应用输入规则"
                ),
            ),
            project_id=project_id,
        )
        return self._persist_run(
            context, request, uuid4(), key,
            {**admission.document(), "schema_debug": receipt},
            admission.business_state.model_dump(mode="json"), None,
            connection=connection, revalidate=revalidate,
        )

    def start_evaluation_sample_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext,
        parent: JobLease, parent_context: TrustedExecutionContext, request: CreateRunRequest,
        project_id: UUID, sample_id: UUID, workflow: dict[str, Any],
        dependencies: dict[str, tuple[str, ...]], *, application_revision: str,
        review_node_id: str | None,
    ) -> RunView:
        scope = RunScope(parent.environment_id, parent.organization_id, parent.run_id)
        self.verify_lease_in_transaction(connection, parent, parent.run_version)
        original = self.stream.locked_run(connection, scope)
        evaluation_id = original["admission"].get("evaluation_id")
        if (
            not dependencies or (str(context.resource_id), context.action) != (
                evaluation_id, "evaluation.execute",
            ) or (context.environment_id, context.organization_id) != (
                scope.environment_id, scope.organization_id,
            ) or context.delegation_id is None or (
                parent_context.delegation_id != context.delegation_id
            ) or (request.application_id, request.manifest_id, request.parent_run_id) != (
                original["application_id"], original["manifest_id"], scope.run_id,
            ) or request.deadline_at > original["deadline_at"]
            or request.input.resource_ids or request.input.source_event_id is not None
            or request.resumed_from_run_id is not None or request.context_grant_id is not None
        ):
            raise PermissionError("样本运行需要同一评估租约和固定应用候选版本")
        admitted = connection.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM quality.evaluation e,jsonb_array_elements(e.fixed_samples) AS sample
                WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
                  AND e.run_id=:run_id AND e.step_id=:step_id AND e.job_id=:job_id
                  AND sample->>'sample_id'=:sample_id
            )
        """), {**scope.parameters(), "step_id": parent.step_id, "job_id": parent.job_id,
               "sample_id": str(sample_id)})
        if not admitted:
            raise PermissionError("样本未登记在当前评估作业")
        admission = Admission(
            request.application_id, request.manifest_id, SCHEMA_DEBUG_VARIABLES, SCHEMA_DEBUG_RULE,
            tuple(NodeDefinition(
                node_id, upstream,
                queue=(
                    SCHEMA_DEBUG_REVIEW_QUEUE if node_id == review_node_id else SCHEMA_DEBUG_QUEUE
                ),
            ) for node_id, upstream in dependencies.items()),
            BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="工作流样本用于候选版本的输出评估",
            ), project_id=project_id,
        )
        return self._persist_run(
            context, request, uuid5(parent.run_id, f"quality-sample/{sample_id}"),
            f"quality-sample:{parent.run_id}:{sample_id}", {
                **admission.document(), "evaluation_sample": {
                    "evaluation_id": evaluation_id, "sample_id": str(sample_id),
                    "workflow": workflow, "application_revision": application_revision,
                },
            }, admission.business_state.model_dump(mode="json"), None, parent_context,
            connection=connection,
        )

    def start_published_workflow_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        key: str, project_id: UUID, workflow: dict[str, Any],
        dependencies: dict[str, tuple[str, ...]], *, application_revision: str,
        trigger: TriggerPublication | None = None,
    ) -> RunView:
        if not connection.in_transaction() or not key.strip() or len(key) > 128:
            raise ValueError("发布任务需要当前事务和有效请求标识")
        if (
            (context.resource_id, context.action) != (request.application_id, "application.run")
            or request.input.resource_ids
            or any(value is not None for value in (
                request.parent_run_id, request.resumed_from_run_id, request.context_grant_id,
            ))
        ):
            raise PermissionError("当前发布任务仅接受本应用的输入")
        run_id = uuid4()
        if trigger is not None or request.input.source_event_id is not None:
            set_scope(connection, RunScope(context.environment_id, context.organization_id, run_id))
            run_id = authenticated_trigger_event(connection, context, request, trigger).run_id
        admission = Admission(
            request.application_id, request.manifest_id, SCHEMA_DEBUG_VARIABLES, SCHEMA_DEBUG_RULE,
            tuple(NodeDefinition(node_id, upstream, queue=PUBLISHED_WORKFLOW_QUEUE)
                  for node_id, upstream in dependencies.items()),
            BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="工作流执行生成应用结果",
            ), project_id=project_id,
        )
        return self._persist_run(
            context, request, run_id, key,
            {
                **admission.document(),
                **({"trigger": trigger.model_dump(mode="json")} if trigger is not None else {}),
                "published_workflow": {
                    "workflow": workflow, "application_revision": application_revision,
                },
            },
            admission.business_state.model_dump(mode="json"), None, connection=connection,
            default_session_id=uuid5(
                request.application_id, f"publish/{context.initiator_id}/{key}",
            ),
        )

    def continuation_targets(
        self, context: TrustedExecutionContext, run_id: UUID,
    ) -> tuple[UUID, UUID | None, str]:
        scope = self._scope(context, run_id, "run.read")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            original = connection.execute(
                text(
                    "SELECT application_id,input->>'source_event_id' AS event_id,"
                    "admission->'trigger' AS trigger,"
                    "CASE WHEN admission ? 'published_workflow' THEN 'published' "
                    "WHEN admission ? 'schema_debug' THEN 'debug' ELSE 'run' END AS kind "
                    "FROM runtime.run "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            ).one_or_none()
        if original is None:
            raise LookupError("当前范围没有对应Run")
        source = None
        if original.event_id is not None:
            source = TriggerPublication.model_validate(original.trigger).source_system_id
        return original.application_id, source, original.kind

    def _continuation_command(self, connection: Connection, scope: RunScope) -> RowMapping | None:
        set_scope(connection, scope)
        return (
            connection.execute(
                text(
                    "SELECT principal_id,client_key,request_hash,result FROM runtime.command "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND operation_id='continueRun'"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )

    def _continuation_view(
        self, connection: Connection, scope: RunScope, child_id: UUID
    ) -> RunView:
        child_scope = RunScope(scope.environment_id, scope.organization_id, child_id)
        continuation = self.stream.read_view(connection, child_scope)
        if continuation.resumed_from_run_id != scope.run_id:
            raise LookupError("关联任务与原Run不一致")
        return continuation

    def _check_continuation_authority(
        self,
        original: dict[str, Any],
        scope: RunScope,
        original_context: TrustedExecutionContext,
        application_context: TrustedExecutionContext,
    ) -> None:
        debug = "schema_debug" in original["admission"]
        operation = "application.debug" if debug else "application.run"
        if (
            application_context.action != operation
            or application_context.resource_id != original["application_id"]
            or application_context.environment_id != scope.environment_id
            or application_context.organization_id != scope.organization_id
            or application_context.executor_id != original_context.executor_id
            or application_context.initiator_id != original["initiator_id"]
            or original_context.initiator_id != original["initiator_id"]
            or application_context.purpose != original_context.purpose
            or application_context.purpose != original["purpose"]
            or (debug and application_context.executor_id != original["executor_id"])
        ):
            raise PermissionError("原任务与当前继续执行授权不一致")

    def _continuation_event(
        self, connection: Connection, scope: RunScope, original: dict[str, Any],
        context: TrustedExecutionContext, source: TrustedExecutionContext | None,
    ) -> TriggerRunEvent | None:
        event_id = original["input"].get("source_event_id")
        if event_id is None:
            return None
        trigger = TriggerPublication.model_validate(original["admission"].get("trigger"))
        if source is None or (
            source.environment_id, source.organization_id, source.resource_id, source.action,
            source.initiator_id, source.executor_id, source.purpose,
        ) != (
            scope.environment_id, scope.organization_id, trigger.source_system_id,
            "source_event.read",
            context.initiator_id, context.executor_id, context.purpose,
        ):
            raise PermissionError("继续执行需要原触发事件的当前读取授权")
        return read_run_trigger_event(
            connection, scope, UUID(event_id), original["application_id"], original["manifest_id"],
            original["initiator_id"], original["purpose"], trigger,
        )

    def continue_run(
        self,
        original_context: TrustedExecutionContext,
        application_context: TrustedExecutionContext,
        run_id: UUID,
        expected_version: int,
        reason: str,
        key: str,
        *,
        revalidate: Callable[[Connection], None] | None = None,
        source_context: TrustedExecutionContext | None = None,
        prepare_published: Callable[
            [Connection, dict[str, Any], CreateRunRequest], PublishedContinuation,
        ] | None = None,
        authorize_debug: DebugContinuationGuard | None = None,
        start_debug: DebugContinuationStart | None = None,
    ) -> RunView:
        scope = self._scope(original_context, run_id, "run.read")
        if not 1 <= len(reason.strip()) <= 2000 or not 1 <= len(key) <= 128:
            raise ValueError("继续执行的依据或请求标识无效")
        digest = request_digest({"expected_version": str(expected_version), "reason": reason})
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            original = self.stream.locked_run(connection, scope)
            self._check_continuation_authority(
                original,
                scope,
                original_context,
                application_context,
            )
            debug = "schema_debug" in original["admission"]
            if debug:
                if authorize_debug is None or start_debug is None:
                    raise PermissionError("调试续接需要原修订和当前执行授权")
                authorize_debug(connection, scope, original)
            event = self._continuation_event(
                connection, scope, original, original_context, source_context,
            )
            previous = self._continuation_command(connection, scope)
            if previous is not None:
                if (
                    previous["principal_id"] != original_context.executor_id
                    or previous["client_key"] != key
                    or previous["request_hash"] != digest
                ):
                    raise IdempotencyConflict("原任务已有继续执行回执")
                return self._continuation_view(
                    connection, scope, UUID(previous["result"]["run_id"])
                )
            if original["version"] != expected_version:
                raise VersionConflict("原任务版本已经变化")
            if original["status"] not in CONTINUABLE_STATES:
                raise PermissionError("原任务状态不允许创建关联任务")
            duration = original["deadline_at"] - original["created_at"]
            if duration.total_seconds() <= 0:
                raise ValueError("原任务没有可沿用的执行期限")
            original_input = dict(original["input"])
            if original_input.get("source_event_id") is None:
                original_input.pop("source_event_id", None)
            request = CreateRunRequest.model_validate(
                {
                    "application_id": original["application_id"],
                    "manifest_id": original["manifest_id"],
                    "resumed_from_run_id": run_id,
                    "input": original_input,
                    "purpose": original["purpose"],
                    "deadline_at": datetime.now(UTC) + duration,
                }
            )
            prepared = None
            if "published_workflow" in original["admission"]:
                if prepare_published is None:
                    raise PermissionError("发布工作流续接需要当前发布与结果授权")
                prepared = prepare_published(connection, original, request)
                continuation = self._persist_run(
                    application_context, request, uuid4(), key,
                    prepared.admission(original["admission"]), original["business_state"],
                    original_context, connection=connection,
                    default_session_id=original["session_id"], published_continuation=prepared,
                )
            elif debug:
                continuation = self._persist_run(
                    application_context, request, uuid4(), key, dict(original["admission"]),
                    original["business_state"], original_context, connection=connection,
                    default_session_id=original["session_id"],
                )
            elif event is None:
                continuation = self.create(
                    application_context, request, key, original_context, connection=connection,
                )
            else:
                continuation = self._persist_run(
                    application_context, request, uuid4(), key, dict(original["admission"]),
                    original["business_state"], original_context, connection=connection,
                )
            child_scope = RunScope(scope.environment_id, scope.organization_id, continuation.run_id)
            if prepared is not None:
                prepared.store_origin(connection, child_scope)
            set_scope(connection, scope)
            receipt = {"run_id": str(continuation.run_id), "reason": reason}
            if event is not None:
                receipt.update(
                    trigger_event_id=str(event.event_id), trigger_event_run_id=str(event.run_id),
                )
            connection.execute(
                text(
                    "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                    "principal_id,operation_id,client_key,request_hash,result) "
                    "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                    "'continueRun',:key,:digest,:result)"
                ).bindparams(bindparam("result", type_=JSONB)),
                {
                    **scope.parameters(),
                    "principal": original_context.executor_id,
                    "key": key,
                    "digest": digest,
                    "result": receipt,
                },
            )
            active = self.activate(
                child_scope, int(continuation.version), authorized=True, connection=connection,
            )
            if debug and start_debug is not None:
                return start_debug(connection, child_scope, active)
            return active

    def read_continuation(
        self,
        original_context: TrustedExecutionContext,
        application_context: TrustedExecutionContext,
        run_id: UUID,
        *,
        revalidate: Callable[[Connection], None] | None = None,
        source_context: TrustedExecutionContext | None = None,
        authorize_debug: DebugContinuationGuard | None = None,
    ) -> RunView | None:
        scope = self._scope(original_context, run_id, "run.read")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            original = self.stream.locked_run(connection, scope)
            self._check_continuation_authority(
                original,
                scope,
                original_context,
                application_context,
            )
            if "schema_debug" in original["admission"]:
                if authorize_debug is None:
                    raise PermissionError("读取调试续接需要当前原修订权限")
                authorize_debug(connection, scope, original)
            self._continuation_event(connection, scope, original, original_context, source_context)
            command = self._continuation_command(connection, scope)
            if command is None:
                return None
            if command["principal_id"] != original_context.executor_id:
                raise PermissionError("当前操作者无权回读原继续执行回执")
            return self._continuation_view(connection, scope, UUID(command["result"]["run_id"]))

    def _verified_late_effects(self, connection: Connection, scope: RunScope) -> set[str]:
        rows = (
            connection.execute(
                text(
                    "SELECT w.document,s.node_key FROM runtime.wait w JOIN runtime.step s "
                    "USING(environment_id,organization_id,run_id,step_id) "
                    "WHERE w.environment_id=:environment_id AND w.organization_id=:organization_id "
                    "AND w.run_id=:run_id AND w.kind='UNKNOWN_WRITE' AND w.status='Pending'"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        completed: set[str] = set()
        requires_work: set[str] = set()
        for row in rows:
            wait = WaitResult.model_validate(row["document"])
            evidence = connection.execute(
                text(
                    "SELECT document FROM runtime.late_evidence "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND document->>'wait_id'=:wait_id "
                    "ORDER BY created_at DESC,event_id DESC LIMIT 1"
                ),
                {**scope.parameters(), "wait_id": str(wait.wait_id)},
            ).scalar_one_or_none()
            if evidence is None:
                raise PermissionError("原任务仍有未知写入，需要核查原请求后继续")
            source = TypeAdapter(ExternalResolution).validate_python(evidence["source"])
            if (
                not source.postconditions_verified
                or source.source_ref != wait.source_ref
                or source.object_version != wait.object_version
                or source.parameter_hash != wait.parameter_hash
                or source.result_ref is None
            ):
                raise PermissionError("原任务的来源核查依据不完整")
            result = self.results.row(connection, scope, source.result_ref)
            latest_version = connection.execute(
                text(
                    "SELECT max(version) FROM runtime.result WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND resource_type='action' AND object_id=:object_id"
                ),
                {**scope.parameters(), "object_id": wait.object_id},
            ).scalar_one()
            if (
                result["resource_type"] != "action"
                or result["object_id"] != wait.object_id
                or result["schema_id"] != "urn:senly:lld:tools:1.0.0#/$defs/ActionResult"
                or result["version"] != latest_version
                or not result["content"]["receipt_refs"]
            ):
                raise PermissionError("原任务的核查结果与当前动作版本不一致")
            if source.outcome == "Succeeded" and result["content"]["status"] == "Verified":
                completed.add(row["node_key"])
            elif (
                source.outcome == "NotExecuted"
                and result["content"]["status"] == "NotExecuted"
                and source.safe_retry_approval_ref is not None
            ):
                requires_work.add(row["node_key"])
            else:
                raise PermissionError("原动作尚未确认成功或取得新的安全执行授权")
        return completed - requires_work

    def _facts(self, connection: Connection, scope: RunScope, run: dict[str, Any]) -> RunFacts:
        steps = (
            connection.execute(
                text(
                    "SELECT status FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            )
            .scalars()
            .all()
        )
        waits = (
            connection.execute(
                text(
                    "SELECT kind,document FROM runtime.wait WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND status='Pending'"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        now = datetime.now(UTC)
        documents = [WaitResult.model_validate(row["document"]) for row in waits]
        return RunFacts(
            run["status"],
            run["deadline_at"],
            now,
            expired_wait=any(wait.expires_at <= now for wait in documents),
            unknown_writes=sum(wait.kind.value == "UNKNOWN_WRITE" for wait in documents),
            ready_steps=steps.count("Ready"),
            inflight_steps=steps.count("Running")
            + sum(wait.kind.value == "EXTERNAL_RESULT" for wait in documents),
            human_waits=sum(wait.kind.value == "HUMAN" for wait in documents),
            device_waits=sum(wait.kind.value == "DEVICE" for wait in documents),
            failed_steps=steps.count("Failed"),
            recovery_impossible="Failed" in steps,
            goal_verified=bool(steps)
            and len(steps) == len(run["admission"]["nodes"])
            and all(status in {"Succeeded", "Skipped"} for status in steps)
            and self._completion_verified(connection, scope, run),
        )

    def _completion_verified(
        self, connection: Connection, scope: RunScope, run: dict[str, Any]
    ) -> bool:
        rule = run["admission"]["completion_rule_ref"]
        if rule == APPROVAL_COMPLETION:
            return verify_approval_completion(connection, scope, self.results)
        if rule == EVALUATION_COMPLETION:
            return verify_evaluation_completion(connection, scope)
        workflow_execution = (
            run["admission"].get("schema_debug") or run["admission"].get("evaluation_sample")
            or run["admission"].get("published_workflow")
        )
        if rule == SCHEMA_DEBUG_RULE and workflow_execution is not None:
            report = self.results.read(connection, scope, uuid5(scope.run_id, SCHEMA_DEBUG_NODE))
            content = cast(dict[str, Any], report.content)
            if str(report.schema_id) != SCHEMA_DEBUG_REPORT or content.get("passed") is not True:
                return False
            admitted = workflow_execution.get("workflow")
            workflow = content.get("workflow")
            if admitted is None:
                return workflow is None
            if workflow is None or workflow["failed_at"] is not None:
                return False
            proof_fields = (
                "revision_ref", "checksum", "output_schema_ref", "output_schema_checksum",
            )
            if not all(workflow[name] == admitted[name] for name in proof_fields):
                return False
            if "routes" in admitted:
                edges = workflow["edges"]
                if any(edge["state"] == "Pending" for edge in edges):
                    return False
                route_keys = ("edge_id", "source_id", "target_id", "label")
                return [tuple(edge[key] for key in route_keys) for edge in edges] == [
                    tuple(route[key] for key in route_keys) for route in admitted["routes"]
                ]
            return True
        if isinstance(self.manifests, TransactionalCompletionProvider):
            return self.manifests.verify_completion_in_transaction(connection, scope, rule)
        return self.manifests.verify_completion(scope.run_id, rule)

    def _set_state(
        self, connection: Connection, scope: RunScope, run: dict[str, Any], target: str
    ) -> None:
        run = self.stream.locked_run(connection, scope)
        if target == run["status"]:
            return
        if (run["status"], target) not in ALLOWED_TRANSITIONS:
            raise ValueError("当前Run转换不满足PRD状态守卫")
        connection.execute(
            text(
                "UPDATE runtime.run SET status=:status,finished_at=:finished "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id AND version=:version"
            ),
            {
                **scope.parameters(),
                "status": target,
                "version": run["version"],
                "finished": datetime.now(UTC) if target in TERMINAL_STATES else None,
            },
        )
        if target in TERMINAL_STATES:
            connection.execute(
                text(
                    "UPDATE runtime.job SET status='Cancelled',lease_owner=NULL,lease_until=NULL "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND status IN ('Ready','Leased')"
                ),
                scope.parameters(),
            )
            pending = (
                connection.execute(
                    text(
                        "SELECT wait_id,document FROM runtime.wait "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND status='Pending' "
                        "AND kind IN ('HUMAN','DEVICE') FOR UPDATE"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .all()
            )
            for wait in pending:
                document = dict(wait["document"])
                document.update(
                    status="Expired" if target == "Expired" else "Cancelled",
                    version=str(int(document["version"]) + 1),
                )
                connection.execute(
                    text(
                        "UPDATE runtime.wait SET status=:status,version=version+1,"
                        "document=:document,"
                        "resolved_at=statement_timestamp() WHERE wait_id=:wait_id "
                        "AND environment_id=:environment_id AND organization_id=:organization_id"
                    ).bindparams(bindparam("document", type_=JSONB)),
                    {
                        **scope.parameters(),
                        "wait_id": wait["wait_id"],
                        "status": document["status"],
                        "document": document,
                    },
                )
            cancelled_steps = (
                connection.execute(
                    text(
                        "UPDATE runtime.step SET status='Cancelled',version=version+1 "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id AND status IN ('Ready','Running','Waiting') "
                        "RETURNING step_id"
                    ),
                    scope.parameters(),
                )
                .scalars()
                .all()
            )
            connection.execute(
                text(
                    "UPDATE runtime.step_attempt a SET status='Cancelled',"
                    "finished_at=statement_timestamp() "
                    "FROM runtime.job j WHERE a.environment_id=j.environment_id "
                    "AND a.organization_id=j.organization_id AND a.job_id=j.job_id "
                    "AND j.environment_id=:environment_id AND j.organization_id=:organization_id "
                    "AND j.run_id=:run_id AND a.status='Running'"
                ),
                scope.parameters(),
            )
            for step_id in cancelled_steps:
                self._publish_step(connection, scope, step_id)
            MessageWriter(self.stream).interrupt(connection, scope)
            if self.harness is not None:
                self.harness.terminal(connection, scope, run, target)
        self.stream.publish(
            connection, scope, "run.finished" if target in TERMINAL_STATES else "run.state_changed"
        )

    def _settle(
        self,
        connection: Connection,
        scope: RunScope,
        *,
        rejected: bool = False,
        source_not_executed: bool = False,
    ) -> None:
        run = self.stream.locked_run(connection, scope)
        if run["status"] in {"WaitingHuman", "WaitingDevice", "Unknown"} and not (
            rejected or source_not_executed
        ):
            statuses = (
                connection.execute(
                    text(
                        "SELECT status FROM runtime.step WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id"
                    ),
                    scope.parameters(),
                )
                .scalars()
                .all()
            )
            if len(statuses) == len(run["admission"]["nodes"]) and all(
                status in {"Succeeded", "Skipped"} for status in statuses
            ):
                # 全部步骤完成后，执行发布中登记的完成谓词检查。
                self._set_state(connection, scope, run, "Running")
                run = self.stream.locked_run(connection, scope)
        facts = self._facts(connection, scope, run)
        self._set_state(
            connection,
            scope,
            run,
            reduce_run(
                replace(
                    facts,
                    rejected=rejected,
                    source_not_executed=source_not_executed,
                    recovery_impossible=facts.recovery_impossible or source_not_executed,
                )
            ),
        )

    def activate(
        self,
        scope: RunScope,
        expected_version: int,
        *,
        authorized: bool,
        connection: Connection | None = None,
    ) -> RunView:
        if connection is not None and not connection.in_transaction():
            raise ValueError("启动任务需要调用方当前事务")
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            run = self.stream.locked_run(connection, scope)
            if run["version"] != expected_version or run["status"] != "Created":
                raise ValueError("任务准入版本或当前状态不一致")
            facts = RunFacts(
                run["status"],
                run["deadline_at"],
                datetime.now(UTC),
                admission_verified=authorized,
                rejected=not authorized,
            )
            target = reduce_run(facts)
            self._set_state(connection, scope, run, target)
            if target == "Running":
                self._schedule(connection, scope, run["admission"])
                current = self.stream.locked_run(connection, scope)
                self._set_state(
                    connection, scope, current, reduce_run(self._facts(connection, scope, current))
                )
            return self.stream.snapshot(connection, scope).run

    def create_scheduled_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        request: CreateRunRequest,
        key: str,
        queue: str,
        node_key: str,
    ) -> tuple[RunView, UUID]:
        if not connection.in_transaction():
            raise ValueError("创建解析任务需要调用方当前事务")
        run = self.create(context, request, key, connection=connection)
        scope = RunScope(run.environment_id, run.organization_id, run.run_id)
        stored = self.stream.locked_run(connection, scope)
        nodes = [item for item in stored["admission"]["nodes"] if item["node_key"] == node_key]
        if len(nodes) != 1 or nodes[0]["queue"] != queue or nodes[0]["dependencies"]:
            raise ValueError("解析发布需要匹配队列的起始节点")
        if stored["status"] == "Created":
            run = self.activate(scope, int(run.version), authorized=True, connection=connection)
        job_id = connection.execute(
            text(
                "SELECT j.job_id FROM runtime.job j JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id,step_id) "
                "WHERE j.environment_id=:environment_id AND j.organization_id=:organization_id "
                "AND j.run_id=:run_id AND j.queue=:queue AND s.node_key=:node_key"
            ),
            {**scope.parameters(), "queue": queue, "node_key": nodes[0]["node_key"]},
        ).scalar_one()
        return run, job_id

    def schedule_evaluation_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        evaluation_id: UUID, project_id: UUID, snapshot_sha256: str,
    ) -> RunView:
        if not connection.in_transaction():
            raise ValueError("评估受理需要调用方当前事务")
        if (
            (context.resource_id, context.action) != (request.manifest_id, "evaluation.run")
            or request.input.text or request.input.resource_ids
            or request.input.variables["manifest_id"] != str(request.manifest_id)
            or request.input.source_event_id is not None
            or any(value is not None for value in (
                request.session_id, request.parent_run_id, request.resumed_from_run_id,
                request.context_grant_id,
            ))
        ):
            raise PermissionError("评估任务需要原候选版本及固定输入")
        admission = Admission(
            request.application_id, request.manifest_id, EVALUATION_INPUT_SCHEMA,
            EVALUATION_COMPLETION, (NodeDefinition(EVALUATION_QUEUE, queue=EVALUATION_QUEUE),),
            BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="评估任务记录质量证据",
            ), project_id=project_id,
        )
        view = self._persist_run(
            context, request, uuid4(), f"quality-evaluation:{evaluation_id}",
            {**admission.document(), "evaluation_id": str(evaluation_id),
             "evaluation_snapshot_sha256": snapshot_sha256},
            admission.business_state.model_dump(mode="json"), None, connection=connection,
        )
        scope = RunScope(view.environment_id, view.organization_id, view.run_id)
        return self.activate(scope, int(view.version), authorized=True, connection=connection)

    @staticmethod
    def inherited_workflow_steps(
        connection: Connection, scope: RunScope,
    ) -> dict[str, dict[str, Any]]:
        set_scope(connection, scope)
        steps = connection.execute(text("""
            WITH RECURSIVE history(run_id, parent_id, application_id, manifest_id, initiator_id,
                                   purpose) AS (
                SELECT run_id,resumed_from_run_id,application_id,manifest_id,initiator_id,purpose
                FROM runtime.run WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id
                  AND (admission ? 'published_workflow' OR admission ? 'schema_debug')
                  AND resumed_from_run_id IS NOT NULL
                UNION
                SELECT p.run_id,p.resumed_from_run_id,p.application_id,p.manifest_id,
                       p.initiator_id,p.purpose FROM history h
                JOIN runtime.run p ON p.environment_id=:environment_id
                  AND p.organization_id=:organization_id AND p.run_id=h.parent_id
                  AND (p.application_id,p.manifest_id,p.initiator_id,p.purpose)
                      =(h.application_id,h.manifest_id,h.initiator_id,h.purpose)
                  AND p.status IN ('Failed','Expired','Cancelled')
                JOIN runtime.command c ON (c.environment_id,c.organization_id,c.run_id)
                      =(p.environment_id,p.organization_id,p.run_id)
                  AND c.operation_id='continueRun' AND c.result->>'run_id'=h.run_id::text
            )
            SELECT s.run_id,s.step_id,s.node_key,s.status,s.result_ref FROM history h
            JOIN runtime.step s ON s.environment_id=:environment_id
              AND s.organization_id=:organization_id AND s.run_id=h.run_id
            JOIN runtime.step child ON child.environment_id=s.environment_id
              AND child.organization_id=s.organization_id AND child.run_id=:run_id
              AND child.node_key=s.node_key AND child.status='Skipped'
            WHERE s.run_id<>:run_id AND s.status='Succeeded' AND s.result_ref IS NOT NULL
        """), scope.parameters()).mappings().all()
        by_node = {step["node_key"]: dict(step) for step in steps}
        if len(by_node) != len(steps):
            raise ValueError("存在多个已完成的原工作流步骤")
        return by_node

    def _schedule(self, connection: Connection, scope: RunScope, admission: dict[str, Any]) -> None:
        rows = (
            connection.execute(
                text(
                    "SELECT step_id,node_key,status,result_ref FROM runtime.step "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        by_key: dict[str, dict[str, Any]] = {row["node_key"]: dict(row) for row in rows}
        incoming: dict[str, list[WorkflowRoute]] = {}
        workflow_execution = (
            admission.get("schema_debug") or admission.get("evaluation_sample")
            or admission.get("published_workflow")
        )
        routes = (
            workflow_execution.get("workflow", {}).get("routes", ()) if workflow_execution else ()
        )
        for raw in routes:
            route = WorkflowRoute.model_validate(raw)
            incoming.setdefault(route.target_id, []).append(route)
        inherited = self.inherited_workflow_steps(connection, scope) if incoming else {}
        original_runs = {item["step_id"]: item["run_id"] for item in inherited.values()}

        @cache
        def read_branch(step_id: UUID, ref: UUID) -> str:
            source = replace(scope, run_id=original_runs.get(step_id, scope.run_id))
            branch = self.read_workflow_branch(connection, source, step_id, ref)
            set_scope(connection, scope)
            return branch

        for node in admission["nodes"]:
            step = by_key.get(node["node_key"])
            if step is not None and step["status"] not in {"Ready", "Waiting"}:
                continue
            if not all(
                key in by_key and by_key[key]["status"] in {"Succeeded", "Skipped"}
                for key in node["dependencies"]
            ):
                continue
            if step is None:
                step_id = uuid4()
                routes = incoming.get(node["node_key"], [])
                skipped = bool(routes) and all(
                    route.state(inherited.get(route.source_id) or by_key.get(route.source_id),
                                read_branch) == "Skipped"
                    for route in routes
                )
                step = {
                    "step_id": step_id, "node_key": node["node_key"],
                    "status": "Skipped" if skipped else "Ready", "result_ref": None,
                }
                connection.execute(
                    text(
                        "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                        "node_key,activation_no,status) VALUES(:environment_id,:organization_id,"
                        ":run_id,:step_id,:node_key,0,:status)"
                    ),
                    {**scope.parameters(), **step},
                )
                by_key[node["node_key"]] = step
                self._publish_step(connection, scope, step_id)
                if skipped:
                    continue
            waiting = connection.execute(
                text(
                    "SELECT 1 FROM runtime.wait WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND step_id=:step_id "
                    "AND status='Pending' LIMIT 1"
                ),
                {**scope.parameters(), "step_id": step["step_id"]},
            ).scalar_one_or_none()
            if waiting is not None:
                continue
            values = {**scope.parameters(), "step_id": step["step_id"], "queue": node["queue"]}
            connection.execute(
                text(
                    "UPDATE runtime.step SET status='Ready',version=version+1 "
                    "WHERE step_id=:step_id "
                    "AND environment_id=:environment_id AND organization_id=:organization_id"
                    " AND status='Waiting'"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.job(job_id,environment_id,organization_id,run_id,step_id,"
                    "queue,available_at,status) VALUES(:job_id,:environment_id,:organization_id,"
                    ":run_id,:step_id,:queue,statement_timestamp(),'Ready') "
                    "ON CONFLICT(environment_id,organization_id,step_id,queue) "
                    "DO UPDATE SET status='Ready',available_at=statement_timestamp() "
                    "WHERE job.status NOT IN ('Ready','Leased','Completed')"
                ),
                {**values, "job_id": uuid4()},
            )

    def read_workflow_branch(
        self, connection: Connection, scope: RunScope, step_id: UUID, ref: UUID,
    ) -> str:
        row = self.results.row(connection, scope, ref)
        if (row["object_id"], row["resource_type"]) != (step_id, "step_output"):
            raise ValueError("分支结果没有绑定当前节点")
        receipt = self.results.read(connection, scope, ref)
        if str(receipt.schema_id) != WORKFLOW_DEBUG_OUTPUT:
            raise ValueError("节点没有已登记的分支结果 Schema")
        branch = receipt.content["variables"].get("branch")
        if isinstance(branch, str) and branch.strip():
            return branch
        raise ValueError("节点结果缺少有效的分支决定")

    def _check_version(self, run: dict[str, Any], expected_version: int) -> None:
        if run["version"] != expected_version:
            raise VersionConflict("当前Run版本已经变化")
        if run["status"] in TERMINAL_STATES:
            raise ValueError("终态Run不能重新执行")

    def _publish_step(
        self,
        connection: Connection,
        scope: RunScope,
        step_id: UUID,
        error: ErrorEnvelope | None = None,
    ) -> UUID:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id"
                ),
                {**scope.parameters(), "step_id": step_id},
            )
            .mappings()
            .one()
        )
        waits = (
            connection.execute(
                text(
                    "SELECT document FROM runtime.wait WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                    "AND status='Pending' ORDER BY wait_id"
                ),
                {**scope.parameters(), "step_id": step_id},
            )
            .scalars()
            .all()
        )
        started_at = connection.execute(
            text(
                "SELECT min(a.started_at) FROM runtime.step_attempt a JOIN runtime.job j "
                "USING(environment_id,organization_id,job_id) "
                "WHERE j.environment_id=:environment_id "
                "AND j.organization_id=:organization_id AND j.run_id=:run_id AND j.step_id=:step_id"
            ),
            {**scope.parameters(), "step_id": step_id},
        ).scalar_one()
        content = {
            "schema_version": "1.0.0",
            **{key: str(value) for key, value in scope.parameters().items()},
            "step_id": str(step_id),
            "node_key": row["node_key"],
            "activation_no": row["activation_no"],
            "status": row["status"],
            "version": str(row["version"]),
            "result_ref": str(row["result_ref"]) if row["result_ref"] else None,
            "blockers": list(waits),
            "started_at": started_at.isoformat() if started_at is not None else None,
            "finished_at": datetime.now(UTC).isoformat()
            if row["status"] in {"Succeeded", "Failed", "Skipped", "Cancelled"}
            else None,
            "error": error.model_dump(mode="json") if error is not None else None,
        }
        reference = uuid4()
        self.results.save(
            connection,
            scope,
            result_ref=reference,
            resource_type="step",
            object_id=step_id,
            version=row["version"],
            schema_id="urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
            schema_version="1.0.0",
            content=content,
        )
        event_type = {
            "Waiting": "step.waiting",
            "Running": "step.started",
        }.get(row["status"], "step.updated")
        event = self.stream.publish(connection, scope, event_type, result_ref=reference)
        self._checkpoint(connection, scope, step_id, row["version"], content)
        return event.event_id

    def _checkpoint(
        self,
        connection: Connection,
        scope: RunScope,
        step_id: UUID,
        version: int,
        step: dict[str, Any],
    ) -> None:
        run = self.stream.locked_run(connection, scope)
        snapshot = self.stream.snapshot(connection, scope)
        steps = (
            connection.execute(
                text(
                    "SELECT step_id,node_key,status,version,result_ref FROM runtime.step "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id ORDER BY node_key,activation_no"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        waits = (
            connection.execute(
                text(
                    "SELECT document FROM runtime.wait WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id ORDER BY wait_id"
                ),
                scope.parameters(),
            )
            .scalars()
            .all()
        )
        document = {
            "schema_version": "1.0.0",
            "snapshot": snapshot.model_dump(mode="json"),
            "manifest_id": str(run["manifest_id"]),
            "input": run["input"],
            "admission": run["admission"],
            "step": step,
            "parent_run_id": str(run["parent_run_id"]) if run["parent_run_id"] else None,
            "resumed_from_run_id": str(run["resumed_from_run_id"])
            if run["resumed_from_run_id"]
            else None,
            "steps": [
                {
                    "step_id": str(item["step_id"]),
                    "node_key": item["node_key"],
                    "status": item["status"],
                    "version": str(item["version"]),
                    "result_ref": str(item["result_ref"]) if item["result_ref"] else None,
                }
                for item in steps
            ],
            "waits": list(waits),
        }
        connection.execute(
            text(
                "INSERT INTO runtime.checkpoint(environment_id,organization_id,run_id,step_id,"
                "version,document) VALUES(:environment_id,:organization_id,:run_id,:step_id,"
                ":version,:document)"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                **scope.parameters(),
                "step_id": step_id,
                "version": version,
                "document": document,
            },
        )

    def read_checkpoint(
        self, context: TrustedExecutionContext, run_id: UUID, step_id: UUID
    ) -> dict[str, Any]:
        scope = self._scope(context, run_id, "run.read")
        with self.engine.begin() as connection:
            self.stream.locked_run(connection, scope)
            document = connection.execute(
                text(
                    "SELECT document FROM runtime.checkpoint WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                    "ORDER BY version DESC LIMIT 1"
                ),
                {**scope.parameters(), "step_id": step_id},
            ).scalar_one_or_none()
            if document is None:
                raise LookupError("当前步骤没有持久检查点")
            return document

    def claim_step(
        self, scope: RunScope, queue: str, owner: UUID, lease_seconds: int, *,
        connection: Connection | None = None,
        job_id: UUID | None = None,
    ) -> JobLease | None:
        def publish(connection: Connection, lease: JobLease) -> UUID:
            actual = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
            return self._publish_step(connection, actual, lease.step_id)

        return RuntimeQueue(self.engine, on_claim=publish).claim(
            scope.environment_id,
            scope.organization_id,
            queue,
            owner,
            lease_seconds,
            run_id=scope.run_id,
            job_id=job_id,
            connection=connection,
        )

    def persist_wait(self, lease: JobLease, wait: WaitResult, expected_version: int) -> RunView:
        return self.persist_waits(lease, (wait,), expected_version)

    def _validate_wait(
        self,
        scope: RunScope,
        step_id: UUID,
        wait: WaitResult,
        verify_unknown: Callable[[WaitResult], bool] | None = None,
    ) -> None:
        self.results.registry.validate_reference(
            "urn:senly:lld:runtime:1.0.0#/$defs/WaitResult", wait.model_dump(mode="json")
        )
        if (
            (wait.environment_id, wait.organization_id, wait.run_id, wait.step_id)
            != (scope.environment_id, scope.organization_id, scope.run_id, step_id)
            or wait.status.value != "Pending"
            or wait.version != "1"
        ):
            raise ValueError("等待记录与当前执行步骤不一致")
        if wait.kind.value == "HUMAN" and wait.question is None:
            raise ValueError("人工等待需要已登记的问题及处理方式")
        if wait.kind.value != "HUMAN" and wait.source_ref is None:
            raise ValueError("外部等待需要原来源引用")
        if (
            wait.answer_schema is not None
            and self.results.schema_versions.get(str(wait.answer_schema.schema_id))
            != wait.answer_schema.schema_version
        ):
            raise ValueError("回答Schema版本没有在当前发布输入中登记")
        if wait.question is not None and (
            wait.question.object_ref != wait.object_id
            or wait.question.parameter_hash != wait.parameter_hash
            or wait.question.expires_at > wait.expires_at
        ):
            raise ValueError("人工问题与当前等待对象、参数或期限不一致")
        if wait.kind.value == "UNKNOWN_WRITE":
            authority = verify_unknown
            if authority is None and self.effects is not None:
                authority = self.effects.verify_unknown
            if authority is None or authority(wait) is not True:
                raise PermissionError("原业务写入缺少当前发送及未知结果依据")

    def _store_wait(
        self, connection: Connection, scope: RunScope, run: dict[str, Any], wait: WaitResult
    ) -> None:
        if wait.kind.value == "UNKNOWN_WRITE":
            unknown = connection.execute(
                text(
                    "SELECT content FROM runtime.result WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND resource_type='action' AND object_id=:object_id AND schema_id=:schema_id "
                    "ORDER BY version DESC LIMIT 1"
                ),
                {
                    **scope.parameters(),
                    "object_id": wait.object_id,
                    "schema_id": "urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
                },
            ).scalar_one_or_none()
            if (
                unknown is None
                or unknown["status"] != "Unknown"
                or unknown["reconciliation_job_id"] is None
            ):
                raise PermissionError("原动作尚未登记未知结果及独立核查责任")
        if wait.expires_at <= datetime.now(UTC) or wait.expires_at > run["deadline_at"]:
            raise ValueError("等待期限不符合当前Run窗口")
        connection.execute(
            text(
                "INSERT INTO runtime.wait(environment_id,organization_id,run_id,step_id,wait_id,"
                "version,kind,status,document) VALUES(:environment_id,:organization_id,:run_id,"
                ":step_id,:wait_id,1,:kind,'Pending',:document)"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                **scope.parameters(),
                "step_id": wait.step_id,
                "wait_id": wait.wait_id,
                "kind": wait.kind.value,
                "document": wait.model_dump(mode="json"),
            },
        )

    def persist_waits(
        self, lease: JobLease, waits: tuple[WaitResult, ...], expected_version: int
    ) -> RunView:
        with self.engine.begin() as connection:
            return self.persist_waits_in_transaction(connection, lease, waits, expected_version)

    def persist_waits_in_transaction(
        self,
        connection: Connection,
        lease: JobLease,
        waits: tuple[WaitResult, ...],
        expected_version: int,
        *,
        verify_unknown: Callable[[WaitResult], bool] | None = None,
    ) -> RunView:
        if not connection.in_transaction():
            raise ValueError("登记执行等待需要调用方当前事务")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        if not waits or len({wait.wait_id for wait in waits}) != len(waits):
            raise ValueError("等待条件必须具有唯一标识且不能为空")
        for wait in waits:
            self._validate_wait(scope, lease.step_id, wait, verify_unknown)
        run = self.stream.locked_run(connection, scope)
        self._check_version(run, expected_version)
        RuntimeQueue(self.engine).validate_lease(connection, lease, observation=True)
        for wait in waits:
            self._store_wait(connection, scope, run, wait)
        connection.execute(
            text(
                "UPDATE runtime.step SET status='Waiting',version=version+1 "
                "WHERE step_id=:step_id AND environment_id=:environment_id "
                "AND organization_id=:organization_id"
            ),
            {**scope.parameters(), "step_id": lease.step_id},
        )
        connection.execute(
            text(
                "UPDATE runtime.job SET status='Cancelled',lease_owner=NULL,lease_until=NULL "
                "WHERE job_id=:job_id"
            ),
            {"job_id": lease.job_id},
        )
        connection.execute(
            text(
                "UPDATE runtime.step_attempt SET status='Succeeded',"
                "finished_at=statement_timestamp() WHERE job_id=:job_id AND fence=:fence"
            ),
            {"job_id": lease.job_id, "fence": lease.fence},
        )
        self._publish_step(connection, scope, lease.step_id)
        target = reduce_run(self._facts(connection, scope, run))
        self._set_state(connection, scope, run, target)
        return self.stream.snapshot(connection, scope).run

    def add_wait_condition(
        self,
        scope: RunScope,
        wait: WaitResult,
        expected_version: int,
        verify_condition: Callable[[WaitResult], bool],
    ) -> RunView:
        self._validate_wait(scope, wait.step_id, wait)
        if verify_condition(wait) is not True:
            raise PermissionError("当前等待条件没有可信来源依据")
        with self.engine.begin() as connection:
            run = self.stream.locked_run(connection, scope)
            self._check_version(run, expected_version)
            step = connection.execute(
                text(
                    "SELECT status FROM runtime.step WHERE step_id=:step_id "
                    "AND environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id FOR UPDATE"
                ),
                {**scope.parameters(), "step_id": wait.step_id},
            ).scalar_one()
            if step != "Waiting":
                raise ValueError("新增条件仅能关联当前没有执行租约的等待步骤")
            self._store_wait(connection, scope, run, wait)
            connection.execute(
                text(
                    "UPDATE runtime.step SET version=version+1 WHERE step_id=:step_id "
                    "AND environment_id=:environment_id AND organization_id=:organization_id"
                ),
                {**scope.parameters(), "step_id": wait.step_id},
            )
            self._publish_step(connection, scope, wait.step_id)
            self._set_state(connection, scope, run, reduce_run(self._facts(connection, scope, run)))
            return self.stream.snapshot(connection, scope).run

    def commit_step(self, lease: JobLease, output_ref: UUID, expected_version: int) -> RunView:
        with self.engine.begin() as connection:
            return self.commit_step_in_transaction(connection, lease, output_ref, expected_version)

    def verify_lease_in_transaction(
        self, connection: Connection, lease: JobLease, expected_version: int
    ) -> None:
        if not connection.in_transaction():
            raise ValueError("租约复验需要调用方当前事务")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        run = self.stream.locked_run(connection, scope)
        self._check_version(run, expected_version)
        RuntimeQueue(self.engine).validate_lease(connection, lease)

    def commit_step_in_transaction(
        self,
        connection: Connection,
        lease: JobLease,
        output_ref: UUID,
        expected_version: int,
    ) -> RunView:
        if not connection.in_transaction():
            raise ValueError("步骤完成需要调用方当前事务")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        run = self.stream.locked_run(connection, scope)
        self._check_version(run, expected_version)
        self.results.read(connection, scope, output_ref)

        def publish(connection: Connection, completed: JobLease) -> UUID:
            return self._publish_step(connection, scope, completed.step_id)

        RuntimeQueue(self.engine, on_complete=publish).complete_in_transaction(
            connection, lease, output_ref, expected_version
        )
        run = self.stream.locked_run(connection, scope)
        self._schedule(connection, scope, run["admission"])
        self._set_state(connection, scope, run, reduce_run(self._facts(connection, scope, run)))
        return self.stream.snapshot(connection, scope).run

    def defer_evaluation_in_transaction(self, connection: Connection, lease: JobLease) -> None:
        self.verify_lease_in_transaction(connection, lease, lease.run_version)
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        values = lease.model_dump()
        connection.execute(text("""
            UPDATE runtime.job SET status='Ready',lease_owner=NULL,lease_until=NULL
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id AND job_id=:job_id AND queue=:queue
            RETURNING job_id
        """), {**values, "queue": EVALUATION_QUEUE}).scalar_one()
        connection.execute(text("""
            UPDATE runtime.step SET status='Ready',version=version+1
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id AND step_id=:step_id
        """), values)
        connection.execute(text("""
            UPDATE runtime.step_attempt SET status='Succeeded',finished_at=statement_timestamp()
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND job_id=:job_id AND fence=:fence
        """), values)
        self._publish_step(connection, scope, lease.step_id)

    def fail_step(self, lease: JobLease, expected_version: int, error: ErrorEnvelope) -> RunView:
        with self.engine.begin() as connection:
            return self.fail_step_in_transaction(connection, lease, expected_version, error)

    def fail_step_in_transaction(
        self,
        connection: Connection,
        lease: JobLease,
        expected_version: int,
        error: ErrorEnvelope,
    ) -> RunView:
        if not connection.in_transaction():
            raise ValueError("步骤失败需要调用方当前事务")
        self.results.registry.validate("ErrorEnvelope", error.model_dump(mode="json"))
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        run = self.stream.locked_run(connection, scope)
        self._check_version(run, expected_version)
        RuntimeQueue(self.engine).validate_lease(connection, lease)
        connection.execute(
            text(
                "UPDATE runtime.step SET status='Failed',version=version+1 "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id AND step_id=:step_id"
            ),
            lease.model_dump(),
        )
        connection.execute(
            text(
                "UPDATE runtime.job SET status='Cancelled',lease_owner=NULL,lease_until=NULL "
                "WHERE job_id=:job_id"
            ),
            lease.model_dump(),
        )
        connection.execute(
            text(
                "UPDATE runtime.step_attempt SET status='Failed',"
                "finished_at=statement_timestamp() "
                "WHERE job_id=:job_id AND fence=:fence"
            ),
            lease.model_dump(),
        )
        self._publish_step(connection, scope, lease.step_id, error)
        self._set_state(connection, scope, run, reduce_run(self._facts(connection, scope, run)))
        return self.stream.snapshot(connection, scope).run

    def reject(
        self,
        scope: RunScope,
        expected_version: int,
        verify_revocation: Callable[[RunScope], bool],
    ) -> RunView:
        if verify_revocation(scope) is not True:
            raise PermissionError("当前拒绝条件缺少可信撤权依据")
        with self.engine.begin() as connection:
            run = self.stream.locked_run(connection, scope)
            self._check_version(run, expected_version)
            facts = replace(self._facts(connection, scope, run), rejected=True)
            self._set_state(connection, scope, run, reduce_run(facts))
            return self.stream.snapshot(connection, scope).run

    def reject_leased_run_in_transaction(
        self, connection: Connection, lease: JobLease, expected_version: int
    ) -> None:
        self.verify_lease_in_transaction(connection, lease, expected_version)
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        run = self.stream.locked_run(connection, scope)
        facts = replace(self._facts(connection, scope, run), rejected=True)
        self._set_state(connection, scope, run, reduce_run(facts))

    def cancel(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        expected_version: int,
        reason: str,
        key: str,
        *,
        revalidate: Callable[[Connection], None] | None = None,
    ) -> tuple[RunView, bool]:
        scope = self._scope(context, run_id, "run.cancel")
        if not reason.strip():
            raise ValueError("取消原因不能为空")
        if not 1 <= len(key) <= 128:
            raise ValueError("取消幂等键长度无效")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            run = self.stream.locked_run(connection, scope)
            command_values = {
                **scope.parameters(),
                "principal": context.executor_id,
                "operation": "cancelRun",
                "key": key,
                "digest": request_digest(
                    {"reason": reason, "expected_version": str(expected_version)}
                ),
            }
            previous = (
                connection.execute(
                    text(
                        "SELECT run_id,request_hash FROM runtime.command "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND principal_id=:principal "
                        "AND operation_id=:operation AND client_key=:key"
                    ),
                    command_values,
                )
                .mappings()
                .one_or_none()
            )
            if previous is not None and (
                previous["run_id"] != run_id or previous["request_hash"] != command_values["digest"]
            ):
                raise IdempotencyConflict("相同取消幂等键对应不同请求")
            if run["status"] in TERMINAL_STATES:
                connection.execute(
                    text(
                        "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                        "principal_id,operation_id,client_key,request_hash,result) "
                        "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                        ":operation,:key,:digest,:result) ON CONFLICT DO NOTHING"
                    ).bindparams(bindparam("result", type_=JSONB)),
                    {**command_values, "result": {"changed": False, "reason": reason}},
                )
                return self.stream.snapshot(connection, scope).run, False
            self._check_version(run, expected_version)
            target = reduce_run(
                RunFacts(run["status"], run["deadline_at"], datetime.now(UTC), cancelled=True)
            )
            self._set_state(connection, scope, run, target)
            connection.execute(
                text(
                    "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                    "principal_id,"
                    "operation_id,client_key,request_hash,result) "
                    "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                    ":operation,:key,:digest,:result)"
                ).bindparams(bindparam("result", type_=JSONB)),
                {**command_values, "result": {"changed": True, "reason": reason}},
            )
            return self.stream.snapshot(connection, scope).run, True

    def decide_wait(
        self, context: TrustedExecutionContext, wait_id: UUID, decision: WaitDecisionInput,
        key: str,
        *, revalidate: Callable[[Connection], None] | None = None,
        authorize_debug: Callable[[Connection, RunScope, dict[str, Any]], None] | None = None,
        resume_debug: (
            Callable[[Connection, RunScope, dict[str, Any], WaitResult], None] | None
        ) = None,
        decision_reason: str | None = None,
    ) -> WaitDecisionResult:
        if context.resource_id != wait_id or context.action != "wait.decide":
            raise PermissionError("当前执行上下文没有等待决定权限")
        if not 1 <= len(key) <= 128:
            raise ValueError("人工决定幂等键长度无效")
        with self.engine.begin() as connection:
            provisional = RunScope(context.environment_id, context.organization_id, UUID(int=0))
            set_scope(connection, provisional)
            if revalidate is not None:
                revalidate(connection)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM runtime.wait WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND wait_id=:wait_id"
                    ),
                    {**provisional.parameters(), "wait_id": wait_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise LookupError("当前范围没有对应等待")
            scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            run = self.stream.locked_run(connection, scope)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM runtime.wait WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND wait_id=:wait_id FOR UPDATE"
                    ),
                    {**scope.parameters(), "wait_id": wait_id},
                )
                .mappings()
                .one()
            )
            document = WaitResult.model_validate(row["document"])
            if document.kind.value != "HUMAN" or document.question is None:
                raise PermissionError("当前等待只能由对应可信事件解除")
            if document.responsible_principal_id is not None and (
                document.responsible_principal_id != context.executor_id
            ):
                raise PermissionError("当前员工不是等待责任人")
            admission = run["admission"]
            harness_wait = document.wake_condition_ref in {"harness-admission", "harness-step"}
            if harness_wait and not isinstance(decision.decision, WaitDecision1):
                raise ValueError("Hook 人工等待需要批准或拒绝决定")
            published = "published_workflow" in admission
            workflow: dict[str, Any] = (
                admission.get("schema_debug") or admission.get("evaluation_sample")
                or admission.get("published_workflow") or {}
            )
            resume = workflow.get("workflow", {}).get("resume")
            if resume is not None and not harness_wait:
                if (
                    authorize_debug is None or (resume_debug is None and not published)
                    or run["purpose"] != context.purpose
                    or document.object_id != scope.run_id
                ):
                    raise PermissionError("当前工作流缺少有效的决定与恢复授权")
                authorize_debug(connection, scope, resume)
            digest_input = decision.model_dump(mode="json")
            if decision_reason is not None:
                digest_input["reason"] = decision_reason
            digest = request_digest(digest_input)
            command_values = {
                **scope.parameters(),
                "principal": context.executor_id,
                "operation": "decideWait",
                "key": key,
                "digest": digest,
            }
            command = (
                connection.execute(
                    text(
                        "SELECT run_id,request_hash,result FROM runtime.command "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND principal_id=:principal AND operation_id=:operation "
                        "AND client_key=:key"
                    ),
                    command_values,
                )
                .mappings()
                .one_or_none()
            )
            if command is not None:
                if (
                    command["run_id"] != scope.run_id
                    or command["request_hash"] != digest
                    or command["result"]["wait_id"] != str(wait_id)
                ):
                    raise IdempotencyConflict("相同决定幂等键对应不同等待或内容")
                return WaitDecisionResult(
                    decision_id=UUID(command["result"]["decision_id"]),
                    version=command["result"]["version"],
                )
            if row["decision_key"] == key:
                if row["decision_hash"] != digest:
                    raise IdempotencyConflict("相同决定幂等键对应不同内容")
                return WaitDecisionResult(
                    decision_id=row["decision_ref"], version=str(row["version"])
                )
            self._check_version(run, run["version"])
            if document.status.value != "Pending" or document.expires_at <= datetime.now(UTC):
                raise ValueError("等待已经结束或超过有效期")
            self.results.registry.decode_wait_decision(
                decision.model_dump(mode="json"),
                question_type=document.question.question_type.value,
                parameter_hash=document.parameter_hash,
                expected_version=str(row["version"]),
                answer_schema_ref=str(document.answer_schema.schema_id)
                if document.answer_schema
                else None,
            )
            if run["deadline_at"] <= datetime.now(UTC):
                raise ValueError("Run已经超过有效期")
            decision_ref = uuid4()
            rejected = (
                isinstance(decision.decision, WaitDecision1)
                and decision.decision.kind == Kind1.REJECT
            )
            updated = document.model_dump(mode="json")
            updated.update(
                version=str(row["version"] + 1),
                status="Rejected" if rejected else "Resolved",
                decision_ref=str(decision_ref),
                resolution_ref=str(decision_ref),
                evidence_refs=list(
                    dict.fromkeys(
                        [str(decision_ref), *[item.root for item in decision.evidence_refs]]
                    )
                ),
            )
            self.results.registry.validate_reference(
                "urn:senly:lld:runtime:1.0.0#/$defs/WaitResult", updated
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                    "principal_id,"
                    "operation_id,client_key,request_hash,result) "
                    "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                    ":operation,:key,:digest,:result)"
                ).bindparams(bindparam("result", type_=JSONB)),
                {
                    **command_values,
                    "result": {
                        "wait_id": str(wait_id),
                        "decision_id": str(decision_ref),
                        "version": updated["version"],
                    },
                },
            )
            connection.execute(
                text(
                    "UPDATE runtime.wait SET status=:status,version=version+1,document=:document,"
                    "decision_key=:key,decision_hash=:digest,decision_ref=:decision_ref,"
                    "decision_document=:decision,resolved_at=statement_timestamp() "
                    "WHERE wait_id=:wait_id AND environment_id=:environment_id "
                    "AND organization_id=:organization_id"
                ).bindparams(
                    bindparam("document", type_=JSONB), bindparam("decision", type_=JSONB)
                ),
                {
                    **scope.parameters(),
                    "wait_id": wait_id,
                    "status": updated["status"],
                    "document": updated,
                    "key": key,
                    "digest": digest,
                    "decision_ref": decision_ref,
                    "decision": {
                        "decision": decision.model_dump(mode="json"),
                        "context": context.model_dump(mode="json"),
                    },
                },
            )
            from senly.ontology.proposals import approve_proposal

            proposal_state = approve_proposal(
                connection, self, context, scope, document, decision, decision_reason,
            )
            if proposal_state != "Failed" and not harness_wait:
                self._complete_wait_gate(
                    connection, scope, row["step_id"], run["admission"], rejected,
                )
            elif run["status"] == "WaitingHuman":
                self._set_state(connection, scope, run, "Running")
            self._schedule(connection, scope, run["admission"])
            drift = ErrorEnvelope(
                code="ONTOLOGY_VERSION_CONFLICT", request_id=uuid4(),
                message="源对象版本已更新，写回已阻断", recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False, related_refs=[str(wait_id)],
            ) if proposal_state == "Failed" else None
            self._publish_step(connection, scope, row["step_id"], drift)
            self._settle(connection, scope, rejected=rejected)
            if (resume is not None and not harness_wait and not rejected
                    and not published and resume_debug is not None):
                original = self.stream.locked_run(connection, scope)
                resume_debug(connection, scope, original, WaitResult.model_validate(updated))
            return WaitDecisionResult(decision_id=decision_ref, version=str(row["version"] + 1))

    def _complete_wait_gate(
        self,
        connection: Connection,
        scope: RunScope,
        step_id: UUID,
        admission: dict[str, Any],
        rejected: bool,
    ) -> None:
        node_key = connection.execute(
            text(
                "SELECT node_key FROM runtime.step WHERE step_id=:step_id "
                "AND environment_id=:environment_id AND organization_id=:organization_id"
            ),
            {**scope.parameters(), "step_id": step_id},
        ).scalar_one()
        node = next(item for item in admission["nodes"] if item["node_key"] == node_key)
        pending = connection.execute(
            text(
                "SELECT 1 FROM runtime.wait WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND step_id=:step_id "
                "AND status='Pending' LIMIT 1"
            ),
            {**scope.parameters(), "step_id": step_id},
        ).scalar_one_or_none()
        target = "Waiting"
        if node["complete_when_wait_resolved"] and pending is None and not rejected:
            target = self._resolved_effect_state(connection, scope, step_id)
        connection.execute(
            text(
                "UPDATE runtime.step SET status=:status,version=version+1 "
                "WHERE step_id=:step_id AND environment_id=:environment_id "
                "AND organization_id=:organization_id"
            ),
            {**scope.parameters(), "step_id": step_id, "status": target},
        )

    def _resolved_effect_state(self, connection: Connection, scope: RunScope, step_id: UUID) -> str:
        documents = (
            connection.execute(
                text(
                    "SELECT decision_document FROM runtime.wait "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                    "AND status='Resolved' AND kind IN ('UNKNOWN_WRITE','EXTERNAL_RESULT') "
                    "AND decision_document->>'outcome'='NotExecuted'"
                ),
                {**scope.parameters(), "step_id": step_id},
            )
            .scalars()
            .all()
        )
        if any(document["safe_retry_approval_ref"] is None for document in documents):
            return "Failed"
        return "Ready" if documents else "Succeeded"

    def expire(self, scope: RunScope, expected_version: int) -> RunView:
        with self.engine.begin() as connection:
            return self.expire_in_transaction(connection, scope, expected_version)

    def expire_in_transaction(
        self, connection: Connection, scope: RunScope, expected_version: int
    ) -> RunView:
        if not connection.in_transaction():
            raise ValueError("任务到期需要调用方当前事务")
        run = self.stream.locked_run(connection, scope)
        if run["status"] in TERMINAL_STATES:
            return self.stream.snapshot(connection, scope).run
        self._check_version(run, expected_version)
        facts = self._facts(connection, scope, run)
        if facts.now < facts.deadline_at and not facts.expired_wait:
            raise ValueError("当前任务及等待仍在有效期内")
        self._set_state(connection, scope, run, reduce_run(facts))
        return self.stream.snapshot(connection, scope).run

    def expire_due(
        self, environment_id: UUID, organization_id: UUID, limit: int = 100
    ) -> list[UUID]:
        if not 1 <= limit <= 100:
            raise ValueError("到期扫描数量必须处于有效范围")
        scope = RunScope(environment_id, organization_id, UUID(int=0))
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            rows = (
                connection.execute(
                    text(
                        "SELECT r.run_id FROM runtime.run r WHERE r.environment_id=:environment_id "
                        "AND r.organization_id=:organization_id "
                        "AND r.status IN ('Created','Running','WaitingHuman',"
                        "'WaitingDevice','Unknown') "
                        "AND (r.deadline_at<=statement_timestamp() "
                        "OR EXISTS (SELECT 1 FROM runtime.wait w "
                        "WHERE w.environment_id=r.environment_id "
                        "AND w.organization_id=r.organization_id "
                        "AND w.run_id=r.run_id AND w.status='Pending' "
                        "AND (w.document->>'expires_at')::timestamptz<=statement_timestamp())) "
                        "ORDER BY r.deadline_at,r.run_id FOR UPDATE OF r SKIP LOCKED LIMIT :limit"
                    ),
                    {**scope.parameters(), "limit": limit},
                )
                .scalars()
                .all()
            )
            for run_id in rows:
                current_scope = RunScope(environment_id, organization_id, run_id)
                run = self.stream.locked_run(connection, current_scope)
                self._set_state(connection, current_scope, run, "Expired")
            return list(rows)

    def append_evidence(
        self, scope: RunScope, step_id: UUID, event_id: UUID, document: dict[str, Any]
    ) -> None:
        with self.engine.begin() as connection:
            self.stream.locked_run(connection, scope)
            existing = connection.execute(
                text(
                    "INSERT INTO runtime.late_evidence(environment_id,organization_id,run_id,"
                    "event_id,"
                    "step_id,document) VALUES(:environment_id,:organization_id,:run_id,:event_id,"
                    ":step_id,:document) ON CONFLICT DO NOTHING RETURNING event_id"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    **scope.parameters(),
                    "step_id": step_id,
                    "event_id": event_id,
                    "document": document,
                },
            ).scalar_one_or_none()
            if existing is None:
                original = (
                    connection.execute(
                        text(
                            "SELECT run_id,step_id,document FROM runtime.late_evidence "
                            "WHERE environment_id=:environment_id "
                            "AND organization_id=:organization_id "
                            "AND event_id=:event_id"
                        ),
                        {**scope.parameters(), "event_id": event_id},
                    )
                    .mappings()
                    .one()
                )
                if (
                    original["run_id"] != scope.run_id
                    or original["step_id"] != step_id
                    or original["document"] != document
                ):
                    raise ValueError("原事件标识已经绑定不同证据")

    def _original_write(
        self, connection: Connection, scope: RunScope, wait_id: UUID
    ) -> tuple[WaitResult, OriginalWriteView, dict[str, Any]]:
        row = (
            connection.execute(
                text(
                    "SELECT document, decision_document FROM runtime.wait "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND wait_id=:wait_id AND kind='UNKNOWN_WRITE'"
                ),
                {**scope.parameters(), "wait_id": wait_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise LookupError("当前任务没有对应的原写入")
        wait = WaitResult.model_validate(row["document"])
        if wait.source_ref is None:
            raise ValueError("原写入缺少来源引用")
        stored = cast(dict[str, Any] | None, row["decision_document"])
        if stored is None:
            late_source = connection.execute(
                text(
                    "SELECT document->'source' FROM runtime.late_evidence "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND document->>'wait_id'=:wait_id "
                    "AND document->'source'->>'result_ref' IS NOT NULL "
                    "ORDER BY created_at DESC,event_id DESC LIMIT 1"
                ),
                {**scope.parameters(), "wait_id": str(wait_id)},
            ).scalar_one_or_none()
            stored = cast(dict[str, Any] | None, late_source)
            if stored is not None:
                receipt = TypeAdapter(ExternalResolution).validate_python(stored)
                self._validate_original_action_result(connection, scope, wait, receipt)
        late = stored is not None and wait.resolution_ref is None
        source: dict[str, Any] = stored if stored is not None else {}
        run = self.stream.snapshot(connection, scope).run
        return (
            wait,
            OriginalWriteView(
                run_id=run.run_id,
                run_version=run.version,
                run_state=run.execution_state,
                business_state=run.business_state.state,
                metering_state=run.metering_state,
                audit_state=run.audit_state,
                wait_id=wait_id,
                object_id=wait.object_id,
                object_version=wait.object_version,
                parameter_hash=wait.parameter_hash,
                source_ref=wait.source_ref,
                status=source.get("outcome", "Unknown"),
                resolution_ref=source.get("resolution_ref"),
                result_ref=source.get("result_ref"),
                safe_retry_approval_ref=source.get("safe_retry_approval_ref"),
                reason=source.get("reconciliation", {}).get("reason"),
                late=late,
            ),
            source,
        )

    def read_original_write(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        wait_id: UUID,
        *,
        revalidate: Callable[[Connection], None] | None = None,
    ) -> OriginalWriteView:
        scope = self._scope(context, run_id, "run.read")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            self.stream.locked_run(connection, scope)
            return self._original_write(connection, scope, wait_id)[1]

    def reconcile_original_write(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        wait_id: UUID,
        expected_version: int,
        reason: str,
        key: str,
        *,
        revalidate: Callable[[Connection], None] | None = None,
        query_original: Callable[
            [WaitResult], ExternalResolution | OriginalWriteReceipt | None
        ] | None = None,
    ) -> OriginalWriteView:
        scope = self._scope(context, run_id, "run.read")
        reason = reason.strip()
        if not reason or len(reason) > 2000:
            raise ValueError("需要有效的原请求核查依据")
        operator = {
            "principal_id": str(context.executor_id),
            "key": key,
            "digest": request_digest({"reason": reason, "expected_version": str(expected_version)}),
            "reason": reason,
        }
        command = {
            **scope.parameters(),
            "principal": context.executor_id,
            "key": key,
            "hash": request_digest({"wait_id": str(wait_id), "request": operator["digest"]}),
            "result": {"wait_id": str(wait_id)},
        }
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            self.stream.locked_run(connection, scope)
            wait, view, source = self._original_write(connection, scope, wait_id)
            reserved = connection.scalar(
                text(
                    "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                    "principal_id,operation_id,client_key,request_hash,result) "
                    "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                    "'reconcileOriginalWrite',:key,:hash,:result) "
                    "ON CONFLICT DO NOTHING RETURNING run_id"
                ).bindparams(bindparam("result", type_=JSONB)),
                command,
            )
            if reserved is None:
                previous = connection.execute(
                    text(
                        "SELECT run_id,request_hash FROM runtime.command WHERE "
                        "environment_id=:environment_id AND organization_id=:organization_id "
                        "AND principal_id=:principal AND operation_id='reconcileOriginalWrite' "
                        "AND client_key=:key"
                    ),
                    command,
                ).one()
                if (previous.run_id, previous.request_hash) != (run_id, command["hash"]):
                    raise IdempotencyConflict("原核查请求已登记不同任务、等待、依据或版本")
                return view
            if view.status != "Unknown":
                check_reconciliation_replay(source, operator)
                return view
            if int(view.run_version) != expected_version:
                raise VersionConflict("当前Run版本已经变化")
            if query_original is None:
                if not isinstance(self.effects, OriginalWriteSource):
                    raise LookupError("原写入来源尚未接入核查")
                query_original = self.effects.query_original
        receipt = query_original(wait)
        verified = receipt.resolution if isinstance(receipt, OriginalWriteReceipt) else receipt
        if verified is not None:
            self.resolve_external_wait(
                scope,
                wait_id,
                expected_version,
                view.source_ref,
                verified.resolution_ref,
                lambda _wait, _source, _receipt: verified,
                revalidate=revalidate,
                reconciliation=operator,
                record_result=(
                    receipt.record_result if isinstance(receipt, OriginalWriteReceipt) else None
                ),
            )
        return self.read_original_write(context, run_id, wait_id, revalidate=revalidate)

    def _validate_original_action_result(
        self,
        connection: Connection,
        scope: RunScope,
        wait: WaitResult,
        verified: ExternalResolution,
    ) -> None:
        if verified.outcome not in {"Succeeded", "NotExecuted"}:
            raise ValueError("原写入仍然未知，不能解除核查等待")
        if verified.result_ref is None:
            raise ValueError("原写入核查需要已登记的不可变动作结果")
        action_result = self.results.row(connection, scope, verified.result_ref)
        if (
            action_result["resource_type"],
            action_result["object_id"],
            action_result["schema_id"],
        ) != (
            "action",
            wait.object_id,
            "urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
        ):
            raise PermissionError("核查结果与原业务动作不一致")
        expected_status = "Verified" if verified.outcome == "Succeeded" else "NotExecuted"
        if (
            action_result["content"]["status"] != expected_status
            or not action_result["content"]["receipt_refs"]
        ):
            raise PermissionError("原写入尚未取得明确来源及后置核验结果")

    def resolve_external_wait(
        self,
        scope: RunScope,
        wait_id: UUID,
        expected_version: int,
        source_ref: str,
        resolution_ref: str,
        verify_source: Callable[[UUID, str, str], ExternalResolution],
        *,
        revalidate: Callable[[Connection], None] | None = None,
        reconciliation: dict[str, str] | None = None,
        record_result: Callable[[Connection], None] | None = None,
    ) -> RunView:
        # 来源认证和回读在事务外完成，当前对象版本在提交时重新比较。
        verified = verify_source(wait_id, source_ref, resolution_ref)
        source_document = TypeAdapter(ExternalResolution).dump_python(verified, mode="json")
        if not verified.postconditions_verified or (
            verified.source_ref != source_ref or verified.resolution_ref != resolution_ref
        ):
            raise PermissionError("来源结果及后置核验尚未完成")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            run = self.stream.locked_run(connection, scope)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM runtime.wait WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND wait_id=:wait_id "
                        "FOR UPDATE"
                    ),
                    {**scope.parameters(), "wait_id": wait_id},
                )
                .mappings()
                .one()
            )
            wait = WaitResult.model_validate(row["document"])
            if wait.kind.value == "HUMAN" or wait.source_ref != source_ref:
                raise PermissionError("可信事件与原等待来源不一致")
            if (
                verified.object_version != wait.object_version
                or verified.parameter_hash != wait.parameter_hash
            ):
                raise PermissionError("可信事件与原等待对象或参数版本不一致")
            if wait.status.value == "Resolved" and wait.resolution_ref == resolution_ref:
                stored = row["decision_document"]
                if TypeAdapter(ExternalResolution).validate_python(stored) != verified:
                    raise IdempotencyConflict("原来源回执已经关联不同结果")
                check_reconciliation_replay(stored, reconciliation)
                return self.stream.snapshot(connection, scope).run
            terminal = run["status"] in TERMINAL_STATES
            if not terminal:
                self._check_version(run, expected_version)
                if wait.status.value != "Pending" or wait.expires_at <= datetime.now(UTC):
                    raise ValueError("原等待已经结束或超过有效期")
                if run["deadline_at"] <= datetime.now(UTC):
                    raise ValueError("当前Run已经到期")
            if record_result is not None:
                record_result(connection)
            if wait.kind.value == "UNKNOWN_WRITE" and (reconciliation is not None or not terminal):
                self._validate_original_action_result(connection, scope, wait, verified)
            if reconciliation is not None:
                source_document["reconciliation"] = reconciliation
            if terminal:
                evidence = {"wait_id": str(wait_id), "source": source_document}
                original = connection.execute(
                    text(
                        "INSERT INTO runtime.late_evidence(environment_id,organization_id,run_id,"
                        "event_id,step_id,document) VALUES(:environment_id,:organization_id,"
                        ":run_id,"
                        ":event_id,:step_id,:document) ON CONFLICT DO NOTHING RETURNING event_id"
                    ).bindparams(bindparam("document", type_=JSONB)),
                    {
                        **scope.parameters(),
                        "event_id": verified.event_id,
                        "step_id": row["step_id"],
                        "document": evidence,
                    },
                ).scalar_one_or_none()
                if original is None:
                    stored = connection.execute(
                        text(
                            "SELECT document FROM runtime.late_evidence "
                            "WHERE environment_id=:environment_id "
                            "AND organization_id=:organization_id AND event_id=:event_id"
                        ),
                        {**scope.parameters(), "event_id": verified.event_id},
                    ).scalar_one()
                    if (
                        stored["wait_id"] != str(wait_id)
                        or TypeAdapter(ExternalResolution).validate_python(stored["source"])
                        != verified
                    ):
                        raise ValueError("原来源事件已经关联不同的迟到证据")
                    check_reconciliation_replay(stored["source"], reconciliation)
                return self.stream.snapshot(connection, scope).run
            updated = wait.model_dump(mode="json")
            updated.update(
                version=str(row["version"] + 1), status="Resolved", resolution_ref=resolution_ref
            )
            updated["evidence_refs"] = list(
                dict.fromkeys([*updated["evidence_refs"], resolution_ref])
            )
            self.results.registry.validate_reference(
                "urn:senly:lld:runtime:1.0.0#/$defs/WaitResult", updated
            )
            if wait.kind.value == "DEVICE" and verified.outcome != "DeviceReady":
                raise PermissionError("当前设备及本人员工条件尚未重新有效")
            connection.execute(
                text(
                    "UPDATE runtime.wait SET status='Resolved',version=version+1,"
                    "document=:document,"
                    "decision_document=:source_document,"
                    "resolved_at=statement_timestamp() WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND wait_id=:wait_id"
                ).bindparams(
                    bindparam("document", type_=JSONB), bindparam("source_document", type_=JSONB)
                ),
                {
                    **scope.parameters(),
                    "wait_id": wait_id,
                    "document": updated,
                    "source_document": source_document,
                },
            )
            failed = False
            if wait.kind.value in {"UNKNOWN_WRITE", "EXTERNAL_RESULT"}:
                pending = connection.execute(
                    text(
                        "SELECT 1 FROM runtime.wait WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND step_id=:step_id AND status='Pending' LIMIT 1"
                    ),
                    {**scope.parameters(), "step_id": row["step_id"]},
                ).scalar_one_or_none()
                if verified.outcome == "Succeeded":
                    if verified.result_ref is None:
                        raise ValueError("已确认源结果需要不可变结果引用")
                    self.results.read(connection, scope, verified.result_ref)
                    next_status = (
                        self._resolved_effect_state(connection, scope, row["step_id"])
                        if pending is None
                        else "Waiting"
                    )
                    failed = next_status == "Failed"
                elif verified.outcome == "NotExecuted":
                    failed = verified.safe_retry_approval_ref is None
                    next_status = "Failed" if failed else "Waiting"
                    if pending is None:
                        next_status = self._resolved_effect_state(connection, scope, row["step_id"])
                        failed = next_status == "Failed"
                else:
                    raise ValueError("原写入仍然未知，不能解除核查等待")
                connection.execute(
                    text(
                        "UPDATE runtime.step SET status=:status,result_ref=:result_ref,"
                        "version=version+1 "
                        "WHERE step_id=:step_id AND environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id"
                    ),
                    {
                        **scope.parameters(),
                        "step_id": row["step_id"],
                        "status": next_status,
                        "result_ref": verified.result_ref,
                    },
                )
            elif wait.kind.value == "DEVICE":
                self._complete_wait_gate(connection, scope, row["step_id"], run["admission"], False)
            self._schedule(connection, scope, run["admission"])
            self._publish_step(connection, scope, row["step_id"])
            self._settle(connection, scope, source_not_executed=failed)
            return self.stream.snapshot(connection, scope).run
