from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.models import ErrorEnvelope, MessageContent, MessageResult, RunSnapshot, RunView, StreamEvent
from senly.contracts.runtime_models import (
    Dependency,
    Kind,
    Run,
    RunStepSpan,
    RunWaitStatus,
    StepAttemptView,
    StepEvidenceNode,
    StepEvidenceView,
    StepEvidenceWait,
    StepOutputView,
    StepSpanPage,
    TechnicalRunItem,
    TechnicalRunKind,
    TechnicalRunSummary,
    TriggerHistoryPage,
    TriggerPage,
    TriggerScheduleView,
    TriggerStateChange,
    TriggerView,
    WaitResult,
)
from senly.identity.models import TrustedExecutionContext
from senly.metering.queries import MeteringQueries

from .admission import PUBLISHED_WORKFLOW_QUEUE, SCHEMA_DEBUG_REPORT
from .cursors import CursorCodec, PageBinding
from .errors import VersionConflict
from .results import RunScope, set_scope
from .service import RunService, request_digest
from .trigger_events import lock_trigger_state
from .workflow_debug import WORKFLOW_DEBUG_OUTPUT


class StepView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: UUID
    node_key: str
    activation_no: int
    status: str
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    queue: str
    dependencies: list[str]
    result_ref: UUID | None
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    error: ErrorEnvelope | None
    blockers: list[WaitResult]
    occurred_at: AwareDatetime | None


class StepPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[StepView]
    as_of: AwareDatetime


class StepDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: StepView
    checkpoint: dict[str, JsonValue] | None
    events: list[StreamEvent]
    as_of: AwareDatetime


class WaitView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wait_id: UUID
    run_id: UUID
    step_id: UUID
    kind: str
    status: str
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    object_id: UUID
    object_version: str
    parameter_hash: str
    question: str | None
    responsible_principal_id: UUID | None
    responsible_role: str | None
    expires_at: AwareDatetime
    resolved_at: AwareDatetime | None
    decision_ref: UUID | None
    created_at: AwareDatetime
    run_state: str
    purpose: str


class WaitPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[WaitView]
    next_cursor: str | None
    as_of: AwareDatetime


class ArtifactView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_ref: UUID
    run_id: UUID
    resource_type: str
    object_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    schema_id: str
    schema_version: str
    created_at: AwareDatetime
    label: str


class ArtifactPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ArtifactView]
    as_of: AwareDatetime


class NotificationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_id: str
    kind: Literal["WAIT", "RUN"]
    title: str
    detail: str
    run_id: UUID
    object_id: UUID | None
    occurred_at: AwareDatetime
    read: bool
    state: str


class NotificationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[NotificationView]
    next_cursor: str | None
    as_of: AwareDatetime


class StatusCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    state: str
    evidence_ref: str | None
    detail: str


class StatusCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    checks: list[StatusCheck]
    checked_at: AwareDatetime


class TechnicalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    application_id: UUID
    steps: list[StepView]
    waits: list[WaitView]
    results: list[ArtifactView]
    events: list[StreamEvent]
    admission: dict[str, JsonValue]
    input: JsonValue
    as_of: AwareDatetime


class RuntimeSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int
    states: dict[str, int]
    pending_waits: int
    recent_runs: list[RunView]
    as_of: AwareDatetime


def _optional_moment(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _inspection_admission(admission: dict[str, JsonValue]) -> dict[str, JsonValue]:
    safe = admission.copy()
    for key in ("schema_debug", "evaluation_sample", "published_workflow"):
        execution = admission.get(key)
        if isinstance(execution, dict) and isinstance(workflow := execution.get("workflow"), dict):
            safe[key] = {
                **execution, "workflow": {name: data for name, data in workflow.items()
                                            if name != "resume"},
            }
    return safe


_TECHNICAL_RUN_DIRECTORY = """
    WITH scoped AS (
        SELECT run_id,environment_id,organization_id,application_id,initiator_id,manifest_id,
            admission->>'project_id' AS project_id,
            CASE WHEN admission ? 'schema_debug' THEN 'debug' ELSE 'service' END AS kind,
            COALESCE(admission->'schema_debug',admission->'published_workflow') AS revision,
            status AS execution_state,purpose,created_at,finished_at,business_state->>'object_id'
                AS business_object_id
        FROM runtime.run
        WHERE environment_id=:environment_id AND organization_id=:organization_id
            AND run_id=ANY(:visible_ids) AND created_at<=:as_of
            AND NOT (admission ? 'evaluation_sample')
            AND (CAST(:project_id AS text) IS NULL OR admission->>'project_id'=:project_id)
    ), filtered AS (
        SELECT * FROM scoped WHERE (CAST(:kind AS text) IS NULL OR kind=:kind)
            AND (CAST(:execution_state AS text) IS NULL OR execution_state=:execution_state)
            AND (CAST(:search AS text) IS NULL OR strpos(lower(concat_ws(' ', run_id,
                application_id,project_id,initiator_id,purpose,business_object_id)),
                lower(:search))>0 OR project_id=ANY(:search_refs)
                OR application_id::text=ANY(:search_refs) OR initiator_id::text=ANY(:search_refs))
    ), page_rows AS (
        SELECT run_id,environment_id,organization_id,application_id,initiator_id,manifest_id,
            project_id,kind,purpose,execution_state,created_at,
            CASE WHEN finished_at IS NOT NULL AND finished_at<=:as_of THEN
                floor(extract(epoch FROM finished_at-created_at)*1000)::bigint::text
            END AS elapsed_ms,
            revision->>'application_revision' AS application_revision,
            revision->'workflow'->>'revision_ref' AS workflow_revision_id
        FROM filtered WHERE (CAST(:before_created AS timestamptz) IS NULL
                OR (created_at,run_id)<(:before_created,:before_run))
        ORDER BY created_at DESC,run_id DESC LIMIT :limit
    )
    SELECT (SELECT count(*) FROM filtered)::text AS total_count,
        (SELECT jsonb_build_object('total',count(*)::text,
            'debug',(count(*) FILTER (WHERE kind='debug'))::text,
            'service',(count(*) FILTER (WHERE kind='service'))::text,
            'failed',(count(*) FILTER (WHERE execution_state='Failed'))::text)
         FROM scoped) AS summary,
        COALESCE((SELECT jsonb_agg(to_jsonb(page_rows) ORDER BY created_at DESC,run_id DESC)
                  FROM page_rows),'[]'::jsonb) AS items
"""


class RuntimeInspection:
    def __init__(self, service: RunService, metering: MeteringQueries | None = None) -> None:
        self.service = service
        self.engine = service.engine
        self.metering = metering

    @staticmethod
    def _scope(context: TrustedExecutionContext, run_id: UUID) -> RunScope:
        return RunScope(context.environment_id, context.organization_id, run_id)

    @staticmethod
    def _collection_scope(context: TrustedExecutionContext) -> RunScope:
        return RunScope(context.environment_id, context.organization_id, UUID(int=0))

    def _events(self, connection: Connection, scope: RunScope) -> list[StreamEvent]:
        rows = (
            connection.execute(
                text(
                    "SELECT event FROM runtime.stream_event WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "ORDER BY sequence"
                ),
                scope.parameters(),
            )
            .scalars()
            .all()
        )
        return [
            self.service.results.registry.decode("StreamEvent", row, StreamEvent) for row in rows
        ]

    def _steps(self, connection: Connection, scope: RunScope) -> list[StepView]:
        run = self.service.stream.locked_run(connection, scope)
        nodes: dict[str, dict[str, Any]] = {
            str(node["node_key"]): {
                "queue": str(node["queue"]),
                "dependencies": [str(item) for item in node["dependencies"]],
            }
            for node in run["admission"]["nodes"]
        }
        rows = (
            connection.execute(
                text(
                    "SELECT step_id,node_key,activation_no,status,version,result_ref "
                    "FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "ORDER BY node_key,activation_no"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        )
        contents = {
            row["object_id"]: row["content"]
            for row in connection.execute(
                text(
                    "SELECT DISTINCT ON (object_id) object_id,content FROM runtime.result "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND resource_type='step' "
                    "ORDER BY object_id,version DESC"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        }
        occurred: dict[UUID, datetime] = {}
        for event in self._events(connection, scope):
            target = self._event_step(event)
            if target is not None and target not in occurred:
                occurred[target] = event.occurred_at
        waits: dict[UUID, list[WaitResult]] = {}
        for row in (
            connection.execute(
                text(
                    "SELECT step_id,document FROM runtime.wait "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND status='Pending' ORDER BY wait_id"
                ),
                scope.parameters(),
            )
            .mappings()
            .all()
        ):
            waits.setdefault(cast(UUID, row["step_id"]), []).append(
                WaitResult.model_validate(row["document"])
            )
        items: list[StepView] = []
        for row in rows:
            step_id = cast(UUID, row["step_id"])
            node = nodes.get(str(row["node_key"]), {"queue": "", "dependencies": []})
            content = cast(dict[str, Any], contents.get(step_id, {}))
            error = content.get("error")
            items.append(
                StepView(
                    environment_id=scope.environment_id,
                    organization_id=scope.organization_id,
                    run_id=scope.run_id,
                    step_id=step_id,
                    node_key=str(row["node_key"]),
                    activation_no=int(row["activation_no"]),
                    status=str(row["status"]),
                    version=str(row["version"]),
                    queue=node["queue"],
                    dependencies=node["dependencies"],
                    result_ref=cast(UUID | None, row["result_ref"]),
                    started_at=_optional_moment(content.get("started_at")),
                    finished_at=_optional_moment(content.get("finished_at")),
                    error=ErrorEnvelope.model_validate(error) if error is not None else None,
                    blockers=waits.get(step_id, []),
                    occurred_at=occurred.get(step_id),
                )
            )
        return items

    def steps(
        self, context: TrustedExecutionContext, run_id: UUID,
        *, revalidate: Callable[[Connection], None] | None = None,
    ) -> StepPage:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            items = self._steps(connection, scope)
        return StepPage(items=items, as_of=datetime.now(UTC))

    def step_detail(
        self, context: TrustedExecutionContext, run_id: UUID, step_id: UUID,
        *, revalidate: Callable[[Connection], None] | None = None,
    ) -> StepDetail:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            items = self._steps(connection, scope)
            selected = next((item for item in items if item.step_id == step_id), None)
            if selected is None:
                raise LookupError("当前Run没有对应Step")
            checkpoint = (
                connection.execute(
                    text(
                        "SELECT document FROM runtime.checkpoint "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id AND step_id=:step_id "
                        "ORDER BY version DESC LIMIT 1"
                    ),
                    {**scope.parameters(), "step_id": step_id},
                ).scalar_one_or_none()
            )
            events = [
                event
                for event in self._events(connection, scope)
                if self._event_step(event) == step_id
            ]
        if checkpoint is not None:
            checkpoint = {
                **checkpoint, "admission": _inspection_admission(checkpoint["admission"]),
            }
        return StepDetail(
            step=selected,
            checkpoint=cast(dict[str, JsonValue] | None, checkpoint),
            events=events,
            as_of=datetime.now(UTC),
        )

    def _run_spans(
        self, context: TrustedExecutionContext, run_id: UUID,
    ) -> list[RunStepSpan]:
        if self.metering is None:
            raise LookupError("当前部署尚未配置原调用记录读取服务")
        return self.metering.run_step_spans(context, run_id)

    def run_spans(
        self, context: TrustedExecutionContext, run_id: UUID,
        *, revalidate: Callable[[Connection], None],
    ) -> StepSpanPage:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            revalidate(connection)
            self.service.stream.locked_run(connection, scope)
            spans = self._run_spans(context, run_id)
        return StepSpanPage(items=spans)

    def step_evidence(
        self, context: TrustedExecutionContext, run_id: UUID, step_id: UUID | None,
        span_id: str | None, *, revalidate: Callable[[Connection], None],
    ) -> StepEvidenceView:
        if step_id is None and span_id is None:
            raise ValueError("查询节点证据需要步骤或Span编号")
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            revalidate(connection)
            steps = self._steps(connection, scope)
            span = None
            if span_id is not None:
                matches = [
                    item for item in self._run_spans(context, run_id)
                    if item.span_id == span_id and (step_id is None or item.step_id == step_id)
                ]
                if len(matches) != 1:
                    raise LookupError("当前运行没有唯一匹配的原Span")
                span = matches[0]
                step_id = span.step_id
            step = next((item for item in steps if item.step_id == step_id), None)
            if step is None:
                raise LookupError("当前运行没有对应步骤")
            run = self.service.stream.snapshot(connection, scope).run
            models = connection.execute(text("""
                SELECT a.job_id,a.fence::text AS attempt_no,a.status,a.started_at,
                       a.finished_at,a.last_error_ref AS error_ref
                FROM runtime.step_attempt a JOIN runtime.job j
                USING(environment_id,organization_id,job_id)
                WHERE j.environment_id=:environment_id AND j.organization_id=:organization_id
                  AND j.run_id=:run_id AND j.step_id=:step_id
                ORDER BY a.started_at,a.job_id,a.fence
            """), {**scope.parameters(), "step_id": step.step_id}).mappings()
            attempts = [StepAttemptView.model_validate(row) for row in models]
            waits = [
                StepEvidenceWait(
                    wait_id=item.wait_id, kind=Kind(item.kind), status=RunWaitStatus(item.status),
                )
                for item in self._waits(connection, [run_id]) if item.step_id == step.step_id
            ]
        return StepEvidenceView(
            run=Run.model_validate(run.model_dump(mode="json")),
            step=StepEvidenceNode.model_validate(step.model_dump(
                mode="json", include=set(StepEvidenceNode.model_fields),
            )),
            span=span, attempts=attempts, waits=waits,
        )

    def step_output(
        self, context: TrustedExecutionContext, run_id: UUID, step_id: UUID, result_ref: UUID,
        *, revalidate: Callable[[Connection], None],
        require_result: Callable[[Connection, UUID], None],
    ) -> StepOutputView:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            revalidate(connection)
            run = self.service.stream.locked_run(connection, scope)
            step = connection.execute(text("""
                SELECT node_key,result_ref FROM runtime.step
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND run_id=:run_id AND step_id=:step_id
            """), {**scope.parameters(), "step_id": step_id}).one_or_none()
            if step is None or step.result_ref is None:
                raise LookupError("当前Run的原步骤没有可读取的输出")
            if step.result_ref != result_ref:
                raise VersionConflict("原步骤的结果引用已经变化")
            require_result(connection, step_id)
            owner = self.service.results.row(connection, scope, result_ref)
            message_output = owner["resource_type"] == "message"
            if message_output:
                require_result(connection, owner["object_id"])
            elif (owner["resource_type"], owner["object_id"]) != ("step_output", step_id):
                raise ValueError("原结果类型或所属步骤不一致")
            result = self.service.results.read(connection, scope, result_ref)
            payload: Any = result.content
            captured_input: JsonValue = None
            output: JsonValue = result.content
            schema_id = str(result.schema_id)
            if message_output:
                if schema_id != "urn:senly:lld:shared:1.0.0#/$defs/MessageResult":
                    raise ValueError("消息结果格式与登记记录不一致")
                message = MessageResult.model_validate(payload)
                content_ref = UUID(message.content_ref)
                body = self.service.results.row(connection, scope, content_ref)
                if (body["resource_type"], body["object_id"], body["version"], body["schema_id"]) != (
                    "message_content", message.message_id, owner["version"],
                    "urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
                ):
                    raise ValueError("消息正文与原消息或版本不一致")
                content = MessageContent.model_validate(
                    self.service.results.read(connection, scope, content_ref).content
                )
                if content.next_part_index != message.next_part_index:
                    raise ValueError("消息正文与已记录的消息进度不一致")
                output = content.text
            elif schema_id == WORKFLOW_DEBUG_OUTPUT:
                captured_input, output = payload.get("input"), payload["variables"]
            elif schema_id == SCHEMA_DEBUG_REPORT:
                workflow = payload.get("workflow")
                if workflow is not None:
                    entries = [entry for entry in workflow["steps"] if (
                        entry["node_id"], entry["result_ref"],
                    ) == (step.node_key, str(result_ref))]
                    if len(entries) != 1:
                        raise ValueError("原工作流报告无法唯一匹配当前步骤")
                    captured_input = entries[0].get("input")
                    output = entries[0].get("output")
                elif "schema_debug" in run["admission"]:
                    captured_input = run["input"].get("variables")
            return StepOutputView(
                run_id=run_id, step_id=step_id, result_ref=result_ref,
                schema_id=schema_id, schema_version=result.schema_version,
                input_available=captured_input is not None, input=captured_input, output=output,
            )

    @staticmethod
    def _event_step(event: StreamEvent) -> UUID | None:
        data = event.model_dump(mode="json")["data"]
        if data.get("kind") != "resource_changed" or data.get("resource_type") != "step":
            return None
        return UUID(str(data["object_id"]))

    def waits_for_run(
        self, context: TrustedExecutionContext, run_id: UUID,
        *, revalidate: Callable[[Connection], None] | None = None,
    ) -> WaitPage:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            items = self._waits(connection, [run_id])
        return WaitPage(items=items, next_cursor=None, as_of=datetime.now(UTC))

    def _waits(self, connection: Connection, visible_ids: list[UUID]) -> list[WaitView]:
        rows = (
            connection.execute(
                text(
                    "SELECT w.wait_id,w.run_id,w.step_id,w.status,w.document,w.resolved_at,"
                    "r.status AS run_state,r.purpose,r.created_at "
                    "FROM runtime.wait w JOIN runtime.run r "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE w.environment_id=:environment_id "
                    "AND w.organization_id=:organization_id AND w.run_id=ANY(:visible_ids) "
                    "ORDER BY r.created_at DESC,w.wait_id"
                ),
                {
                    "environment_id": self._scope_environment(connection),
                    "organization_id": self._scope_organization(connection),
                    "visible_ids": visible_ids,
                },
            )
            .mappings()
            .all()
        )
        items: list[WaitView] = []
        for row in rows:
            document = WaitResult.model_validate(row["document"])
            items.append(
                WaitView(
                    wait_id=document.wait_id,
                    run_id=document.run_id,
                    step_id=document.step_id,
                    kind=document.kind.value,
                    status=document.status.value,
                    version=document.version,
                    object_id=document.object_id,
                    object_version=document.object_version,
                    parameter_hash=document.parameter_hash,
                    question=document.question.prompt_text if document.question else None,
                    responsible_principal_id=document.responsible_principal_id,
                    responsible_role=document.responsible_role,
                    expires_at=document.expires_at,
                    resolved_at=cast(datetime | None, row["resolved_at"]),
                    decision_ref=document.decision_ref,
                    created_at=cast(datetime, row["created_at"]),
                    run_state=str(row["run_state"]),
                    purpose=str(row["purpose"]),
                )
            )
        return items

    @staticmethod
    def _scope_environment(connection: Connection) -> UUID:
        return UUID(
            str(connection.scalar(text("SELECT current_setting('senly.environment_id')")))
        )

    @staticmethod
    def _scope_organization(connection: Connection) -> UUID:
        return UUID(
            str(connection.scalar(text("SELECT current_setting('senly.organization_id')")))
        )

    def waits(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        kind: str | None,
        status: str | None,
        limit: int,
        cursor: str | None,
    ) -> WaitPage:
        if not visible_ids:
            return WaitPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        offset = int(cursor) if cursor is not None else 0
        if offset < 0:
            raise ValueError("等待列表游标无效")
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            items = self._waits(connection, visible_ids)
        selected = [
            item
            for item in items
            if (kind is None or item.kind == kind) and (status is None or item.status == status)
        ]
        page = selected[offset : offset + limit]
        next_cursor = str(offset + limit) if len(selected) > offset + limit else None
        return WaitPage(items=page, next_cursor=next_cursor, as_of=datetime.now(UTC))

    def artifacts(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        *,
        revalidate: Callable[[Connection], None] | None = None,
    ) -> ArtifactPage:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            self.service.stream.locked_run(connection, scope)
            rows = (
                connection.execute(
                    text(
                        "SELECT result_ref,resource_type,object_id,version,schema_id,"
                        "schema_version,created_at FROM runtime.result "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id ORDER BY created_at,result_ref"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .all()
            )
        items = [
            ArtifactView(
                result_ref=cast(UUID, row["result_ref"]),
                run_id=run_id,
                resource_type=str(row["resource_type"]),
                object_id=cast(UUID, row["object_id"]),
                version=str(row["version"]),
                schema_id=str(row["schema_id"]),
                schema_version=str(row["schema_version"]),
                created_at=cast(datetime, row["created_at"]),
                label=self.artifact_label(str(row["resource_type"]), str(row["schema_id"])),
            )
            for row in rows
        ]
        return ArtifactPage(items=items, as_of=datetime.now(UTC))

    @staticmethod
    def artifact_label(resource_type: str, schema_id: str) -> str:
        return {
            "step": "步骤结果",
            "step_output": "节点输出",
            "message": "会话消息",
            "message_content": "消息正文",
            "reference": "引用依据",
            "action": "业务动作",
            "usage": "用量记录",
            "audit": "审计证据",
        }.get(resource_type, schema_id)

    def notifications(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        limit: int,
        cursor: str | None,
    ) -> NotificationPage:
        if not visible_ids:
            return NotificationPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        offset = int(cursor) if cursor is not None else 0
        if offset < 0:
            raise ValueError("通知列表游标无效")
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            waits = self._waits(connection, visible_ids)
            finished = self._run_rows(connection, context, visible_ids, only_finished=True)
        items: list[NotificationView] = []
        for wait in waits:
            if wait.responsible_principal_id is not None and (
                wait.responsible_principal_id != context.executor_id
            ):
                continue
            items.append(
                NotificationView(
                    notification_id="wait:" + str(wait.wait_id),
                    kind="WAIT",
                    title=wait.question or "任务需要人工处理",
                    detail=wait.purpose,
                    run_id=wait.run_id,
                    object_id=wait.object_id,
                    occurred_at=wait.created_at,
                    read=wait.status != "Pending",
                    state=wait.status,
                )
            )
        for run in finished:
            items.append(
                NotificationView(
                    notification_id="run:" + str(run.run_id),
                    kind="RUN",
                    title="任务" + self._state_label(run.execution_state.value),
                    detail=run.business_state.state or "运行状态已更新",
                    run_id=run.run_id,
                    object_id=None,
                    occurred_at=run.deadline_at,
                    read=True,
                    state=run.execution_state.value,
                )
            )
        items.sort(key=lambda item: item.occurred_at, reverse=True)
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if len(items) > offset + limit else None
        return NotificationPage(items=page, next_cursor=next_cursor, as_of=datetime.now(UTC))

    @staticmethod
    def _state_label(state: str) -> str:
        return {
            "Succeeded": "已完成",
            "Failed": "执行失败",
            "Cancelled": "已取消",
            "Expired": "已到期",
            "Rejected": "已拒绝",
        }.get(state, state)

    def _read_run(self, context: TrustedExecutionContext, run_id: UUID) -> RunView:
        current = context.model_copy(update={"resource_id": run_id, "action": "run.read"})
        return self.service.get(current, run_id).run

    def _run_rows(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        *,
        only_finished: bool = False,
    ) -> list[RunView]:
        filters = " AND finished_at IS NOT NULL" if only_finished else ""
        rows = (
            connection.execute(
                text(
                    "SELECT run_id FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=ANY(:visible_ids)"
                    + filters
                    + " ORDER BY created_at DESC"
                ),
                {
                    "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "visible_ids": visible_ids,
                },
            )
            .scalars()
            .all()
        )
        return [self._read_run(context, cast(UUID, run_id)) for run_id in rows]

    @staticmethod
    def _trigger_nodes(admission: dict[str, Any]) -> list[dict[str, Any]]:
        nodes = [node for node in admission["nodes"] if node["node_key"].startswith("trigger-")]
        publication = admission.get("trigger")
        if publication is not None and "published_workflow" in admission:
            nodes.append({
                "node_key": publication["node_key"], "queue": PUBLISHED_WORKFLOW_QUEUE,
                "dependencies": [],
            })
        return nodes

    @staticmethod
    def _trigger_schedule(
        connection: Connection, context: TrustedExecutionContext, admission: dict[str, Any],
        node_key: str, enabled: bool,
    ) -> TriggerScheduleView | None:
        trigger = admission.get("trigger")
        if (
            node_key.split(":", 1)[0] != "trigger-schedule"
            or trigger is None or trigger["node_key"] != node_key
        ):
            return None
        row = connection.execute(text("""
            SELECT s.trigger_revision,s.cron,s.timezone,s.next_run_at,
                   latest.scheduled_at AS last_scheduled_at,latest.disposition AS last_disposition
            FROM runtime.cron_schedule s LEFT JOIN LATERAL (
                SELECT scheduled_at,disposition FROM runtime.cron_occurrence c
                WHERE c.environment_id=s.environment_id AND c.organization_id=s.organization_id
                  AND c.trigger_id=s.trigger_id AND c.trigger_revision=s.trigger_revision
                ORDER BY scheduled_at DESC LIMIT 1
            ) latest ON true
            WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id
              AND s.trigger_id=:trigger_id AND s.trigger_revision=:revision
        """), {
            "environment_id": context.environment_id, "organization_id": context.organization_id,
            "trigger_id": UUID(trigger["trigger_id"]), "revision": trigger["revision"],
        }).mappings().one_or_none()
        if row is None:
            return None
        return TriggerScheduleView.model_validate(
            {**row, "next_run_at": row["next_run_at"] if enabled else None},
        )

    def triggers(
        self, context: TrustedExecutionContext, visible_ids: list[UUID]
    ) -> TriggerPage:
        if not visible_ids:
            return TriggerPage(items=[], as_of=datetime.now(UTC))
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            rows = (
                connection.execute(
                    text(
                        "SELECT run_id,application_id,admission,created_at FROM runtime.run "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=ANY(:visible_ids) "
                        "ORDER BY created_at DESC"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "visible_ids": visible_ids,
                    },
                )
                .mappings()
                .all()
            )
            states = {
                (cast(UUID, row["application_id"]), str(row["node_key"])): bool(row["enabled"])
                for row in connection.execute(
                    text(
                        "SELECT (result->>'application_id')::uuid AS application_id,"
                        "result->>'node_key' AS node_key,(result->>'enabled')::boolean AS enabled "
                        "FROM runtime.command WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id "
                        "AND operation_id='setTriggerState' "
                        "ORDER BY created_at,principal_id,client_key"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                    },
                )
                .mappings()
                .all()
            }
            discovered: dict[tuple[UUID, str], TriggerView] = {}
            for row in rows:
                application_id = cast(UUID, row["application_id"])
                admission = cast(dict[str, Any], row["admission"])
                for node in self._trigger_nodes(admission):
                    node_key = str(node["node_key"])
                    key = (application_id, node_key)
                    if key in discovered:
                        continue
                    enabled = states.get(key, True)
                    discovered[key] = TriggerView(
                        application_id=application_id,
                        node_key=node_key,
                        queue=str(node["queue"]),
                        dependencies=[Dependency(root=str(item)) for item in node["dependencies"]],
                        source_run_id=cast(UUID, row["run_id"]),
                        discovered_at=cast(datetime, row["created_at"]),
                        enabled=enabled,
                        schedule=self._trigger_schedule(
                            connection, context, admission, node_key, enabled,
                        ),
                    )
        return TriggerPage(items=list(discovered.values()), as_of=datetime.now(UTC))

    def trigger_history(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        application_id: UUID,
        node_key: str,
        *,
        cursors: CursorCodec,
        cursor: str | None,
        limit: int,
    ) -> TriggerHistoryPage:
        if not visible_ids or not node_key.startswith("trigger-"):
            raise PermissionError("当前范围没有对应的触发器历史")
        filters = request_digest({
            "resource": "trigger_state_history",
            "application_id": str(application_id),
            "node_key": node_key,
            "run_ids": sorted(str(item) for item in visible_ids),
        })
        position = cursors.decode_page(cursor, context, filters) if cursor else None
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            cutoff = (
                position.as_of
                if position is not None
                else connection.execute(text("SELECT statement_timestamp()")).scalar_one()
            )
            scope = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "application": application_id,
                "node": node_key,
                "visible": visible_ids,
            }
            visible = connection.execute(
                text(
                    "SELECT EXISTS(SELECT 1 FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization AND application_id=:application "
                    "AND run_id=ANY(:visible) AND (admission->'nodes' @> CAST(:nodes AS jsonb) "
                    "OR (admission ? 'published_workflow' AND admission->'trigger'->>'node_key' "
                    "=:node)))"
                ).bindparams(bindparam("nodes", type_=JSONB)),
                {**scope, "nodes": [{"node_key": node_key}]},
            ).scalar_one()
            if not visible:
                raise PermissionError("当前范围没有对应的触发器历史")
            boundary = ""
            parameters = {**scope, "as_of": cutoff, "limit": limit + 1}
            if position is not None:
                boundary = "WHERE (occurred_at, command_position)<(:before_at, :before_position) "
                parameters.update(before_at=position.created_at, before_position=position.run_id)
            rows = (
                connection.execute(
                    text(
                        "SELECT * FROM (SELECT run_id AS source_run_id, created_at AS occurred_at,"
                        "(result->>'enabled')::boolean AS enabled,"
                        "CAST(substring(encode(sha256(convert_to("
                        "principal_id::text || ':' || client_key, 'UTF8')), 'hex'), 1, 32) "
                        "AS uuid) AS command_position FROM runtime.command "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND run_id=ANY(:visible) AND operation_id='setTriggerState' "
                        "AND result->>'application_id'=CAST(:application AS text) "
                        "AND result->>'node_key'=:node AND created_at<=:as_of) AS history "
                        f"{boundary}ORDER BY occurred_at DESC, command_position DESC LIMIT :limit"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(
                context, filters, last["occurred_at"], last["command_position"], cutoff
            )
        return TriggerHistoryPage(
            application_id=application_id,
            node_key=node_key,
            items=[
                TriggerStateChange(
                    enabled=row["enabled"],
                    source_run_id=row["source_run_id"],
                    occurred_at=row["occurred_at"],
                )
                for row in rows[:limit]
            ],
            next_cursor=next_cursor,
            as_of=cutoff,
        )

    def set_trigger_state(
        self,
        context: TrustedExecutionContext,
        application_id: UUID,
        node_key: str,
        enabled: bool,
        key: str,
        *,
        visible_ids: list[UUID],
        revalidate_source: Callable[[Connection, UUID], None],
    ) -> TriggerView:
        if not node_key.startswith("trigger-"):
            raise ValueError("当前节点不是流程触发器")
        if not 1 <= len(key) <= 128:
            raise ValueError("触发器状态幂等键长度无效")
        if not visible_ids:
            raise PermissionError("当前范围没有可读取的触发器来源")
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            lock_trigger_state(
                connection, context.environment_id, context.organization_id, application_id,
                node_key,
            )
            row = (
                connection.execute(
                    text(
                        "SELECT run_id FROM runtime.run "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND application_id=:application_id "
                        "AND run_id=ANY(:visible_ids) "
                        "AND (admission->'nodes' @> CAST(:nodes AS jsonb) OR "
                        "(admission ? 'published_workflow' "
                        "AND admission->'trigger'->>'node_key'=:node)) "
                        "ORDER BY created_at DESC,run_id DESC LIMIT 1"
                    ).bindparams(bindparam("nodes", type_=JSONB)),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "application_id": application_id,
                        "visible_ids": visible_ids,
                        "nodes": [{"node_key": node_key}],
                        "node": node_key,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise LookupError("当前应用没有登记的触发器节点")
            source_run_id = cast(UUID, row["run_id"])
            payload = {
                "application_id": str(application_id),
                "node_key": node_key,
                "enabled": enabled,
            }
            digest = request_digest(payload)
            connection.execute(
                text(
                    "INSERT INTO runtime.command(environment_id,organization_id,run_id,"
                    "principal_id,operation_id,client_key,request_hash,result,created_at) "
                    "VALUES(:environment_id,:organization_id,:run_id,:principal,"
                    "'setTriggerState',:key,:digest,:result,clock_timestamp()) "
                    "ON CONFLICT DO NOTHING"
                ).bindparams(bindparam("result", type_=JSONB)),
                {
                    "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "run_id": source_run_id,
                    "principal": context.executor_id,
                    "key": key,
                    "digest": digest,
                    "result": payload,
                },
            )
            stored = (
                connection.execute(
                    text(
                        "SELECT c.request_hash,c.result,c.run_id,r.admission,r.created_at "
                        "FROM runtime.command c JOIN runtime.run r "
                        "USING(environment_id,organization_id,run_id) "
                        "WHERE c.environment_id=:environment_id "
                        "AND c.organization_id=:organization_id AND c.principal_id=:principal "
                        "AND c.operation_id='setTriggerState' AND c.client_key=:key"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "principal": context.executor_id,
                        "key": key,
                    },
                )
                .mappings()
                .one()
            )
            if stored["request_hash"] != digest or stored["result"] != payload:
                raise ValueError("相同幂等键对应不同触发器状态")
            stored_run_id = cast(UUID, stored["run_id"])
            if stored_run_id not in visible_ids:
                raise PermissionError("当前范围已失去对原触发器来源的读取权限")
            revalidate_source(connection, stored_run_id)
            node = next(
                item
                for item in self._trigger_nodes(cast(dict[str, Any], stored["admission"]))
                if str(item["node_key"]) == node_key
            )
            schedule = self._trigger_schedule(
                connection, context, cast(dict[str, Any], stored["admission"]), node_key, enabled,
            )
        return TriggerView(
            application_id=application_id,
            node_key=node_key,
            queue=str(node["queue"]),
            dependencies=[Dependency(root=str(item)) for item in node["dependencies"]],
            source_run_id=stored_run_id,
            discovered_at=cast(datetime, stored["created_at"]),
            enabled=enabled,
            schedule=schedule,
        )

    @staticmethod
    def status_check(snapshot: RunSnapshot) -> StatusCheckView:
        run = snapshot.run
        usage = next(
            (item.result_ref for item in snapshot.resources if item.resource_type.value == "usage"),
            None,
        )
        audit = next(
            (item.result_ref for item in snapshot.resources if item.resource_type.value == "audit"),
            None,
        )
        return StatusCheckView(
            run=run,
            checks=[
                StatusCheck(
                    name="运行状态",
                    state=run.execution_state.value,
                    evidence_ref=str(run.run_id) + ":version:" + run.version,
                    detail="Run版本与事件水位固定于当前快照",
                ),
                StatusCheck(
                    name="业务状态",
                    state=run.business_state.state or run.business_state.authority.value,
                    evidence_ref=next(iter(run.business_state.evidence_refs), None),
                    detail=(
                        run.business_state.state
                        or run.business_state.not_applicable_reason
                        or "当前任务尚未取得源业务状态"
                    ),
                ),
                StatusCheck(
                    name="计量状态",
                    state=run.metering_state.value,
                    evidence_ref=usage,
                    detail="已关联计量记录" if usage else "当前快照尚无计量回执",
                ),
                StatusCheck(
                    name="审计状态",
                    state=run.audit_state.value,
                    evidence_ref=audit,
                    detail="已关联审计记录" if audit else "当前快照尚无审计证据",
                ),
            ],
            checked_at=datetime.now(UTC),
        )

    def technical(
        self,
        context: TrustedExecutionContext,
        run_id: UUID,
        *,
        revalidate: Callable[[Connection], None] | None = None,
        project_id: UUID | None = None,
        kind: TechnicalRunKind | None = None,
    ) -> TechnicalView:
        scope = self._scope(context, run_id)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            if revalidate is not None:
                revalidate(connection)
            run = self.service.stream.locked_run(connection, scope)
            admission = run["admission"]
            if project_id is not None and admission.get("project_id") != str(project_id):
                raise PermissionError("运行不属于当前项目")
            if kind is not None and (
                "evaluation_sample" in admission
                or kind.value != ("debug" if "schema_debug" in admission else "service")
            ):
                raise PermissionError("运行与当前来源不一致")
            snapshot = self.service.stream.snapshot(connection, scope)
            steps = self._steps(connection, scope)
            waits = self._waits(connection, [run_id])
            events = self._events(connection, scope)
            rows = (
                connection.execute(
                    text(
                        "SELECT result_ref,resource_type,object_id,version,schema_id,"
                        "schema_version,created_at FROM runtime.result "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id ORDER BY created_at,result_ref"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .all()
            )
        return TechnicalView(
            run=snapshot.run,
            application_id=run["application_id"],
            steps=steps,
            waits=waits,
            results=[
                ArtifactView(
                    result_ref=cast(UUID, row["result_ref"]),
                    run_id=run_id,
                    resource_type=str(row["resource_type"]),
                    object_id=cast(UUID, row["object_id"]),
                    version=str(row["version"]),
                    schema_id=str(row["schema_id"]),
                    schema_version=str(row["schema_version"]),
                    created_at=cast(datetime, row["created_at"]),
                    label=self.artifact_label(str(row["resource_type"]), str(row["schema_id"])),
                )
                for row in rows
            ],
            events=events,
            admission=_inspection_admission(admission),
            input=cast(JsonValue, run["input"]),
            as_of=datetime.now(UTC),
        )

    def technical_directory(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        filters: dict[str, str | None],
        limit: int,
        as_of: datetime,
        page: PageBinding | None,
        *,
        search_refs: list[str],
    ) -> tuple[list[TechnicalRunItem], TechnicalRunSummary, str]:
        if context.action != "run.read" or not 1 <= limit <= 100:
            raise PermissionError("当前技术运行目录缺少读取权限或有效分页条件")
        scope = self._collection_scope(context)
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            row = connection.execute(text(_TECHNICAL_RUN_DIRECTORY), {
                **scope.parameters(), **filters, "visible_ids": visible_ids,
                "as_of": as_of, "limit": limit + 1, "search_refs": search_refs,
                "before_created": page.created_at if page else None,
                "before_run": page.run_id if page else None,
            }).mappings().one()
        return (
            [TechnicalRunItem.model_validate(item) for item in row["items"]],
            TechnicalRunSummary.model_validate(row["summary"]),
            row["total_count"],
        )

    def summary(self, context: TrustedExecutionContext, visible_ids: list[UUID]) -> RuntimeSummary:
        if not visible_ids:
            return RuntimeSummary(
                total=0,
                states={},
                pending_waits=0,
                recent_runs=[],
                as_of=datetime.now(UTC),
            )
        with self.engine.begin() as connection:
            set_scope(connection, self._collection_scope(context))
            state_rows = (
                connection.execute(
                    text(
                        "SELECT status,count(*) AS total FROM runtime.run "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=ANY(:visible_ids) "
                        "GROUP BY status"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "visible_ids": visible_ids,
                    },
                )
                .mappings()
                .all()
            )
            pending = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM runtime.wait WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND status='Pending' "
                        "AND run_id=ANY(:visible_ids)"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "visible_ids": visible_ids,
                    },
                )
                or 0
            )
            recent_ids = (
                connection.execute(
                    text(
                        "SELECT run_id FROM runtime.run WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=ANY(:visible_ids) "
                        "ORDER BY created_at DESC LIMIT 5"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "visible_ids": visible_ids,
                    },
                )
                .scalars()
                .all()
            )
        states = {str(row["status"]): int(row["total"]) for row in state_rows}
        return RuntimeSummary(
            total=sum(states.values()),
            states=states,
            pending_waits=pending,
            recent_runs=[self._read_run(context, cast(UUID, item)) for item in recent_ids],
            as_of=datetime.now(UTC),
        )
