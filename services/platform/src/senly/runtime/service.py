import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionInput, WaitDecisionResult
from senly.contracts.models import CreateRunRequest, ErrorEnvelope, RunSnapshot, RunView
from senly.contracts.runtime_models import WaitResult
from senly.identity.models import TrustedExecutionContext

from .admission import EffectAuthority, ManifestProvider
from .errors import IdempotencyConflict, VersionConflict
from .lifecycle import ALLOWED_TRANSITIONS, TERMINAL_STATES, RunFacts, reduce_run
from .messages import MessageWriter
from .queue import JobLease, RuntimeQueue
from .results import RunScope, set_scope
from .stream import StreamStore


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


class RunService:
    def __init__(
        self,
        stream: StreamStore,
        manifests: ManifestProvider,
        *,
        mode: str,
        effects: EffectAuthority | None = None,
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
        self.manifests = manifests
        self.mode = mode
        self.effects = effects

    def _scope(self, context: TrustedExecutionContext, run_id: UUID, action: str) -> RunScope:
        if context.resource_id != run_id or context.action != action:
            raise PermissionError("当前执行上下文不包含所需Run权限")
        return RunScope(context.environment_id, context.organization_id, run_id)

    def get(self, context: TrustedExecutionContext, run_id: UUID) -> RunSnapshot:
        scope = self._scope(context, run_id, "run.read")
        with self.engine.begin() as connection:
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
    ) -> RunView:
        if not 1 <= len(key) <= 128:
            raise ValueError("请求幂等键长度无效")
        admission = self.manifests.admit(context, request)
        self.results.registry.decode_run_request(
            request.model_dump(mode="json", exclude_unset=True),
            input_schema_ref=admission.input_schema_ref,
        )
        if context.purpose != request.purpose:
            raise PermissionError("当前授权用途与任务用途不一致")
        run_id = uuid4()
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
            "session": request.session_id,
            "parent": request.parent_run_id,
            "purpose": request.purpose,
            "input": request.input.model_dump(mode="json"),
            "admission": admission.document(),
            "business": admission.business_state.model_dump(mode="json"),
            "resumed": request.resumed_from_run_id,
        }
        with self.engine.begin() as connection:
            set_scope(connection, scope)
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
                if original["admission"] != admission.document():
                    raise PermissionError("原发布版本的执行配置已经变化")
                if original["status"] not in {"Failed", "Expired", "Cancelled"} or (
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
            for node in admission.nodes:
                if node.dependencies and node.node_key not in completed_keys:
                    continue
                connection.execute(
                    text(
                        "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                        "node_key,activation_no,status) VALUES(:environment_id,:organization_id,"
                        ":run_id,"
                        ":step_id,:node_key,0,:status)"
                    ),
                    {
                        **scope.parameters(),
                        "step_id": uuid4(),
                        "node_key": node.node_key,
                        "status": "Skipped" if node.node_key in completed_keys else "Ready",
                    },
                )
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
            return self.stream.snapshot(connection, scope).run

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
            and self.manifests.verify_completion(
                scope.run_id, run["admission"]["completion_rule_ref"]
            ),
        )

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

    def activate(self, scope: RunScope, expected_version: int, *, authorized: bool) -> RunView:
        with self.engine.begin() as connection:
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

    def _schedule(self, connection: Connection, scope: RunScope, admission: dict[str, Any]) -> None:
        rows = (
            connection.execute(
                text(
                    "SELECT step_id,node_key,status FROM runtime.step "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        by_key: dict[str, dict[str, Any]] = {row["node_key"]: dict(row) for row in rows}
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
                step = {"step_id": step_id, "node_key": node["node_key"], "status": "Ready"}
                connection.execute(
                    text(
                        "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                        "node_key,activation_no,status) VALUES(:environment_id,:organization_id,"
                        ":run_id,:step_id,:node_key,0,'Ready')"
                    ),
                    {**scope.parameters(), **step},
                )
                by_key[node["node_key"]] = step
                self._publish_step(connection, scope, step_id)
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
        self, scope: RunScope, queue: str, owner: UUID, lease_seconds: int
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
        )

    def persist_wait(self, lease: JobLease, wait: WaitResult, expected_version: int) -> RunView:
        return self.persist_waits(lease, (wait,), expected_version)

    def _validate_wait(self, scope: RunScope, step_id: UUID, wait: WaitResult) -> None:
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
            if self.effects is None or self.effects.verify_unknown(wait) is not True:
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
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        if not waits or len({wait.wait_id for wait in waits}) != len(waits):
            raise ValueError("等待条件必须具有唯一标识且不能为空")
        for wait in waits:
            self._validate_wait(scope, lease.step_id, wait)
        with self.engine.begin() as connection:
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
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        with self.engine.begin() as connection:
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

    def fail_step(self, lease: JobLease, expected_version: int, error: ErrorEnvelope) -> RunView:
        self.results.registry.validate("ErrorEnvelope", error.model_dump(mode="json"))
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        with self.engine.begin() as connection:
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

    def cancel(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        expected_version: int,
        reason: str,
        key: str,
    ) -> tuple[RunView, bool]:
        scope = self._scope(context, run_id, "run.cancel")
        if not reason.strip():
            raise ValueError("取消原因不能为空")
        if not 1 <= len(key) <= 128:
            raise ValueError("取消幂等键长度无效")
        with self.engine.begin() as connection:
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
        self, context: TrustedExecutionContext, wait_id: UUID, decision: WaitDecisionInput, key: str
    ) -> WaitDecisionResult:
        if context.resource_id != wait_id or context.action != "wait.decide":
            raise PermissionError("当前执行上下文没有等待决定权限")
        if not 1 <= len(key) <= 128:
            raise ValueError("人工决定幂等键长度无效")
        with self.engine.begin() as connection:
            provisional = RunScope(context.environment_id, context.organization_id, UUID(int=0))
            set_scope(connection, provisional)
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
            digest = request_digest(decision.model_dump(mode="json"))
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
            self._complete_wait_gate(connection, scope, row["step_id"], run["admission"], rejected)
            self._schedule(connection, scope, run["admission"])
            self._publish_step(connection, scope, row["step_id"])
            self._settle(connection, scope, rejected=rejected)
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

    def resolve_external_wait(
        self,
        scope: RunScope,
        wait_id: UUID,
        expected_version: int,
        source_ref: str,
        resolution_ref: str,
        verify_source: Callable[[UUID, str, str], ExternalResolution],
    ) -> RunView:
        # 来源认证和回读在事务外完成，当前对象版本在提交时重新比较。
        verified = verify_source(wait_id, source_ref, resolution_ref)
        source_document = TypeAdapter(ExternalResolution).dump_python(verified, mode="json")
        if not verified.postconditions_verified or (
            verified.source_ref != source_ref or verified.resolution_ref != resolution_ref
        ):
            raise PermissionError("来源结果及后置核验尚未完成")
        with self.engine.begin() as connection:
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
                if row["decision_document"] != source_document:
                    raise IdempotencyConflict("原来源回执已经关联不同结果")
                return self.stream.snapshot(connection, scope).run
            if run["status"] in TERMINAL_STATES:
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
                    if stored != evidence:
                        raise ValueError("原来源事件已经关联不同的迟到证据")
                return self.stream.snapshot(connection, scope).run
            self._check_version(run, expected_version)
            if wait.status.value != "Pending" or wait.expires_at <= datetime.now(UTC):
                raise ValueError("原等待已经结束或超过有效期")
            if run["deadline_at"] <= datetime.now(UTC):
                raise ValueError("当前Run已经到期")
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
                if wait.kind.value == "UNKNOWN_WRITE":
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
                    expected_status = (
                        "Verified" if verified.outcome == "Succeeded" else "NotExecuted"
                    )
                    if (
                        action_result["content"]["status"] != expected_status
                        or not action_result["content"]["receipt_refs"]
                    ):
                        raise PermissionError("原写入尚未取得明确来源及后置核验结果")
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
