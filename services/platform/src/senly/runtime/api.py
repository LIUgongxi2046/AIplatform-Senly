import asyncio
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import UUID
from xml.etree.ElementTree import ParseError

from fastapi import APIRouter, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sse_starlette import EventSourceResponse, JSONServerSentEvent, ServerSentEvent
from starlette.concurrency import run_in_threadpool

from senly.assets.revisions import AssetService
from senly.catalog.launch import PublishedWorkflowRuns
from senly.content.errors import ContentFailure
from senly.contracts.core_models import ControlledResult, WaitDecisionInput, WaitDecisionResult
from senly.contracts.governance_models import AuditPage
from senly.contracts.models import (
    ContinueRunInput,
    CreateRunRequest,
    ErrorEnvelope,
    OriginalWriteView,
    RecoveryAction,
    RunSnapshot,
    RunState,
    RunView,
    StreamEvent,
)
from senly.contracts.runtime_models import (
    StepEvidenceView,
    StepOutputView,
    StepSpanPage,
    TechnicalRunKind,
    TechnicalRunPage,
    TechnicalRunSummary,
    TriggerHistoryPage,
    TriggerPage,
    TriggerView,
    WaitResult,
)
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretAccessError
from senly.identity.service import IdentityService
from senly.metering.queries import MeteringQueries

from .authority import DirectDecision, RuntimeSourceAccess, RuntimeSourceAuthority
from .cron import CronWorker, install_cron_worker
from .cursors import CursorCodec
from .errors import (
    CursorMismatch,
    CursorUnavailable,
    DebugContinuationEvidenceUnavailable,
    DebugContinuationReceiptRequired,
    IdempotencyConflict,
    VersionConflict,
)
from .inspection import (
    ArtifactPage,
    NotificationPage,
    RuntimeInspection,
    RuntimeSummary,
    StatusCheckView,
    StepDetail,
    StepPage,
    TechnicalView,
    WaitPage,
)
from .lifecycle import TERMINAL_STATES
from .published_authority import PublishedRunAuthority
from .results import RunScope, set_scope
from .schema_debug import (
    SchemaDebug,
    TerminalDebugContinuation,
    WorkflowModelContinuation,
    WorkflowModelIdentity,
    WorkflowResumeProof,
)
from .service import (
    ExternalResolution,
    OriginalWriteReceipt,
    PublishedContinuation,
    RunService,
    request_digest,
)
from .webhooks import WebhookReceiver, webhook_router
from .workflow_authority import check_workflow_authority, original_asset_authorizer

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type SpanId = Annotated[str, Field(pattern="^[a-f0-9]{16}$")]
type PublishedWorkflowAssets = Callable[[Request], AssetService]
type ListAuthority = Callable[[Request], tuple[TrustedExecutionContext | None, list[UUID]]]
type OriginalWriteLookup = Callable[
    [Request, TrustedExecutionContext, WaitResult, str, str],
    ExternalResolution | OriginalWriteReceipt | None,
]
type OnWaitDecided = Callable[
    [Request, TrustedExecutionContext, UUID, WaitDecisionInput, WaitDecisionResult], None
]


class CancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(min_length=1)]
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class CancelResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    changed: bool


class RunPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[RunView]
    next_cursor: str | None
    as_of: AwareDatetime


class SubmissionStep(BaseModel):
    step_id: UUID
    node_key: str
    status: str


class TriggerStateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    enabled: bool


def install_runtime(
    application: FastAPI,
    service: RunService,
    authorize: Authorize,
    cursors: CursorCodec,
    list_authority: ListAuthority,
    *,
    source_authorities: tuple[RuntimeSourceAuthority, ...] = (),
    direct_decision: DirectDecision | None = None,
    audit: AuditStore | None = None,
    metering: MeteringQueries | None = None,
    original_write_lookup: OriginalWriteLookup | None = None,
    webhooks: WebhookReceiver | None = None,
    cron_worker: CronWorker | None = None,
    schema_debug: SchemaDebug | None = None,
    published_workflow_assets: PublishedWorkflowAssets | None = None,
    on_wait_decided: OnWaitDecided | None = None,
) -> None:
    if service.mode != application.state.identity_service.settings.mode:
        raise ValueError("运行服务与可信身份入口的环境模式不一致")
    errors: dict[type[Exception], tuple[int, str, str]] = {
        VersionConflict: (409, "VERSION_CONFLICT", "当前Run版本已经变化"),
        IdempotencyConflict: (409, "IDEMPOTENCY_CONFLICT", "原请求标识对应不同内容"),
        DebugContinuationEvidenceUnavailable: (
            409, "DEBUG_CONTINUATION_EVIDENCE_UNAVAILABLE",
            "原调试未保存固定工作流执行依据，无法继续。可以返回查看原记录及已保存的结果。",
        ),
        DebugContinuationReceiptRequired: (
            409, "DEBUG_CONTINUATION_RECEIPT_REQUIRED",
            "原模型调用仍待核对。请返回原调试查询原调用回执，确认后再继续。",
        ),
        CursorMismatch: (400, "CURSOR_MISMATCH", "事件位置与游标不一致"),
        CursorUnavailable: (410, "CURSOR_EXPIRED", "事件游标已经失效，需要重新读取快照"),
        PermissionError: (403, "RESOURCE_DENIED", "当前主体没有所需资源权限"),
        LookupError: (404, "RESOURCE_UNAVAILABLE", "当前范围没有对应资源"),
        ValueError: (422, "INVALID_RUNTIME_INPUT", "请求不满足当前格式或业务条件"),
        IntegrityError: (409, "PERSISTENCE_CONFLICT", "持久记录存在版本或范围冲突"),
    }
    if webhooks is not None:
        errors[SecretAccessError] = (
            503, "WEBHOOK_CREDENTIAL_UNAVAILABLE", "当前触发器验签服务不可用",
        )
        errors[ParseError] = errors[ValueError]

    async def runtime_error(request: Request, error: Exception) -> JSONResponse:
        if isinstance(error, ContentFailure):
            status, code, message = error.status_code, error.code, str(error)
        else:
            selected = next(kind for kind in errors if isinstance(error, kind))
            status, code, message = errors[selected]
        body = ErrorEnvelope(
            code=code,
            request_id=request.state.request_id,
            message=message,
            recovery_action=RecoveryAction.READ_CURRENT,
            retryable=False,
            related_refs=[],
        )
        return JSONResponse(body.model_dump(mode="json"), status_code=status)

    for kind in errors:
        application.add_exception_handler(kind, runtime_error)
    application.add_exception_handler(ContentFailure, runtime_error)
    if webhooks is not None:
        if webhooks.runs is not service or (
            webhooks.identity is not application.state.identity_service
        ):
            raise ValueError("Webhook 入口需要使用应用当前的运行和身份服务")
        application.include_router(webhook_router(webhooks))
    if cron_worker is not None:
        install_cron_worker(application, service, cron_worker)
    application.include_router(
        build_router(
            service,
            authorize,
            cursors,
            list_authority,
            source_authorities=source_authorities,
            direct_decision=direct_decision,
            audit=audit,
            metering=metering,
            original_write_lookup=original_write_lookup,
            schema_debug=schema_debug,
            published_workflow_assets=published_workflow_assets,
            on_wait_decided=on_wait_decided,
            application=application,
        )
    )


def build_router(
    service: RunService,
    base_authorize: Authorize,
    cursors: CursorCodec,
    base_list_authority: ListAuthority,
    *,
    source_authorities: tuple[RuntimeSourceAuthority, ...] = (),
    direct_decision: DirectDecision | None = None,
    audit: AuditStore | None = None,
    metering: MeteringQueries | None = None,
    original_write_lookup: OriginalWriteLookup | None = None,
    schema_debug: SchemaDebug | None = None,
    published_workflow_assets: PublishedWorkflowAssets | None = None,
    on_wait_decided: OnWaitDecided | None = None,
    application: FastAPI | None = None,
) -> APIRouter:
    if source_authorities and direct_decision is None:
        raise ValueError("来源授权需要当前直接权限判定入口")
    router = APIRouter(prefix="/api/v1")
    inspection = RuntimeInspection(service, metering)
    published_executor = None
    published_authority = None
    if published_workflow_assets is not None:
        published_executor = schema_debug if schema_debug is not None else SchemaDebug(service)
        published_authority = PublishedRunAuthority(service)
        source_authorities = (*source_authorities, published_authority)
    debug_authority = (published_authority or PublishedRunAuthority(service)
                       if schema_debug is not None else None)

    def source_access(request: Request, run_id: UUID, action: str) -> RuntimeSourceAccess | None:
        if action not in {"run.read", "run.cancel"}:
            return None
        decision = direct_decision(request, run_id, action) if direct_decision is not None else None
        scope_hint = decision if isinstance(decision, TrustedExecutionContext) else None
        if scope_hint is not None and (
            scope_hint.resource_id != run_id or scope_hint.action != action
        ):
            raise PermissionError("直接权限范围与当前Run或操作不一致")
        matches = [
            access
            for source in source_authorities
            if (access := source.authorize(request, run_id, action, scope_hint=scope_hint))
            is not None
        ]
        if not matches and debug_authority is not None:
            debug = debug_authority.debug_access(request, run_id, action, scope_hint=scope_hint)
            if debug is not None:
                matches.append(debug)
        if len(matches) > 1:
            raise ValueError("原Run存在多个来源授权登记")
        if not matches:
            return None
        access = matches[0]
        if access.context.resource_id != run_id or access.context.action != action:
            raise PermissionError("来源授权与当前Run或操作不一致")
        return access

    def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
        access = source_access(request, resource_id, action)
        return (
            access.context if access is not None else base_authorize(request, resource_id, action)
        )

    def inspection_access(request: Request, run_id: UUID) -> RuntimeSourceAccess:
        access = source_access(request, run_id, "run.read")
        if access is not None:
            return access
        context = base_authorize(request, run_id, "run.read")
        return RuntimeSourceAccess(context, revalidate_contexts(request, context))

    def list_authority(
        request: Request, *, include_debug: bool = False,
    ) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        context, visible_ids = base_list_authority(request)
        if context is None and visible_ids:
            raise PermissionError("列表身份范围缺少有效授权")
        combined = set(visible_ids)
        listings = [source.list_runs for source in source_authorities]
        if include_debug and debug_authority is not None:
            listings.append(debug_authority.list_debug_runs)
        for listing in listings:
            current, identifiers = listing(request)
            if not identifiers:
                continue
            if (
                current is None
                or current.action != "run.read"
                or current.resource_id not in identifiers
            ):
                raise PermissionError("来源列表缺少原Run读取授权")
            if context is None:
                context = current
            if (
                current.environment_id,
                current.organization_id,
                current.executor_id,
                current.purpose,
                current.policy_version,
            ) != (
                context.environment_id,
                context.organization_id,
                context.executor_id,
                context.purpose,
                context.policy_version,
            ):
                raise PermissionError("来源列表与当前身份范围不一致")
            combined.update(identifiers)
        return context, sorted(combined)

    def read_snapshot(
        request: Request, run_id: UUID
    ) -> tuple[TrustedExecutionContext, RunSnapshot]:
        access = source_access(request, run_id, "run.read")
        context = (
            access.context if access is not None else base_authorize(request, run_id, "run.read")
        )
        snapshot = service.get(
            context, run_id, revalidate=access.revalidate if access is not None else None
        )
        return context, snapshot

    def personalize(snapshot: RunSnapshot, context: TrustedExecutionContext) -> RunSnapshot:
        cursor = cursors.encode(context, snapshot.run.run_id, UUID(snapshot.run.cursor))
        return snapshot.model_copy(
            update={"run": snapshot.run.model_copy(update={"cursor": cursor})}
        )

    def workflow_origin(request: Request, connection: Connection) -> WorkflowModelIdentity:
        actor = trusted_request_identity(request)
        authority = cast(IdentityService, request.app.state.identity_service)
        store = authority.store
        if not isinstance(store, PostgresIdentityStore):
            raise TypeError("发布工作流需要持久身份存储")
        selected = None
        if actor.transport == "SESSION":
            if actor.session_digest is None:
                raise PermissionError("发布工作流缺少当前登录范围")
            selected = store.read_scope_in_transaction(connection, actor.session_digest)
            if selected is None:
                raise PermissionError("发布工作流缺少当前岗位范围")
        return WorkflowModelIdentity(authentication=actor, scope=selected)

    @router.post("/runs", response_model=RunView, status_code=202, operation_id="createRun")
    def create_run(
        request: Request,
        body: CreateRunRequest,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> RunView:
        context = authorize(request, body.application_id, "application.run")
        if body.input.source_event_id is not None:
            raise PermissionError("原触发事件只能由已认证来源创建 Run")
        resume_context = None
        if body.resumed_from_run_id is not None:
            resume_context = authorize(request, body.resumed_from_run_id, "run.read")
        parent_context = None
        if body.parent_run_id is not None:
            parent_context = authorize(request, body.parent_run_id, "run.read")
        revalidate = revalidate_contexts(request, *(
            item for item in (context, resume_context, parent_context) if item is not None
        ))
        run = None
        if published_executor is not None and published_workflow_assets is not None:
            launcher = PublishedWorkflowRuns(published_executor, published_workflow_assets(request))
            run = launcher.submit_if_catalog_release(
                context, body, key, revalidate,
                lambda connection: workflow_origin(request, connection),
            )
        if run is None:
            run = service.submit(
                context, body, key, resume_context, parent_context, revalidate=revalidate,
            )
        return run.model_copy(
            update={"cursor": cursors.encode(context, run.run_id, UUID(run.cursor))}
        )

    @router.get("/runtime/application-activity", operation_id="readApplicationActivity")
    def application_activity(
        request: Request, created_after: AwareDatetime,
        application_id: Annotated[list[UUID], Query(min_length=1, max_length=100)],
    ) -> dict[UUID, dict[str, int]]:
        context, visible = list_authority(request)
        if context is None or not visible:
            return {}
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            rows = connection.execute(text("""
                SELECT application_id, count(*) AS total,
                    count(*) FILTER (WHERE status='Succeeded') AS succeeded,
                    count(*) FILTER (WHERE metering_state='NotApplicable') AS unmetered
                FROM runtime.run
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                    AND purpose=:purpose AND run_id=ANY(:visible) AND application_id=ANY(:apps)
                    AND created_at>:started AND created_at<=CURRENT_TIMESTAMP
                GROUP BY application_id
            """), {**scope.parameters(), "purpose": context.purpose, "visible": visible,
                   "apps": application_id, "started": created_after})
            return {row.application_id: {"total": row.total, "succeeded": row.succeeded,
                                         "unmetered": row.unmetered} for row in rows}

    @router.get("/applications/{application_id}/submissions/{submission_id}/steps",
                response_model=list[SubmissionStep], operation_id="readSubmittedWorkflowSteps")
    def submitted_workflow_steps(
        request: Request, application_id: UUID, submission_id: UUID, manifest_id: UUID,
    ) -> list[SubmissionStep]:
        context = base_authorize(request, application_id, "application.run")
        if published_authority is None:
            raise LookupError("当前环境没有发布工作流")
        with service.engine.begin() as connection:
            run_id = published_authority.submitted_run(
                connection, request, application_id, manifest_id, submission_id,
            )
            if run_id is None:
                return []
            scope = RunScope(context.environment_id, context.organization_id, run_id)
            rows = connection.execute(text("""
                SELECT s.step_id,s.node_key,s.status FROM runtime.run r
                JOIN runtime.step s USING(environment_id,organization_id,run_id)
                CROSS JOIN LATERAL jsonb_array_elements(r.admission->'nodes')
                    WITH ORDINALITY AS n(node,position)
                WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                    AND r.run_id=:run_id AND n.node->>'node_key'=s.node_key
                ORDER BY n.position,s.activation_no
            """), scope.parameters()).mappings()
            return [SubmissionStep.model_validate(row) for row in rows]

    @router.get("/runs", response_model=RunPage, operation_id="listRuns")
    def list_runs(
        request: Request,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        execution_state: RunState | None = None,
        project_id: UUID | None = None,
        application_id: UUID | None = None,
        parent_run_id: UUID | None = None,
        purpose: str | None = None,
        search: str | None = None,
        created_after: datetime | None = None,
    ) -> RunPage:
        context, visible_ids = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("列表身份范围缺少有效授权")
            return RunPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        filters = {
            "execution_state": execution_state.value if execution_state is not None else None,
            "project_id": str(project_id) if project_id else None,
            "application_id": application_id,
            "parent_run_id": parent_run_id,
            "purpose": purpose,
            "search": search,
            "created_after": created_after,
        }
        digest = request_digest(
            {key: str(value) if value is not None else None for key, value in filters.items()}
        )
        page = cursors.decode_page(cursor, context, digest) if cursor is not None else None
        as_of = page.as_of if page is not None else datetime.now(UTC)
        rows = service.list_ids(
            context,
            visible_ids,
            filters,
            limit,
            as_of,
            page.created_at if page is not None else None,
            page.run_id if page is not None else None,
        )
        items: list[RunView] = []
        for row in rows[:limit]:
            run_id = row["run_id"]
            access = inspection_access(request, run_id)
            current = access.context
            scope = RunScope(current.environment_id, current.organization_id, run_id)
            with service.engine.begin() as connection:
                set_scope(connection, scope)
                access.revalidate(connection)
                view = service.stream.read_view(connection, scope)
            items.append(view.model_copy(update={
                "cursor": cursors.encode(current, run_id, UUID(view.cursor)),
            }))
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(context, digest, last["created_at"], last["run_id"], as_of)
        return RunPage(items=items, next_cursor=next_cursor, as_of=as_of)

    @router.get(
        "/runtime/technical-runs", response_model=TechnicalRunPage,
        operation_id="listTechnicalRuns",
    )
    def list_technical_runs(
        request: Request,
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        project_id: UUID | None = None,
        kind: TechnicalRunKind | None = None,
        execution_state: RunState | None = None,
        search: Annotated[str | None, Query(max_length=200)] = None,
        search_ref: Annotated[list[UUID] | None, Query()] = None,
    ) -> TechnicalRunPage:
        context, visible_ids = list_authority(request, include_debug=True)
        if context is None:
            if cursor is not None:
                raise PermissionError("当前范围无法继续读取原技术运行目录")
            return TechnicalRunPage(
                items=[],
                summary=TechnicalRunSummary(total="0", debug="0", service="0", failed="0"),
                total_count="0", next_cursor=None, as_of=datetime.now(UTC),
            )

        def current_scope_identity() -> tuple[UUID | None, str | None]:
            actor = trusted_request_identity(request)
            if actor.transport != "SESSION":
                return None, None
            identity: IdentityService = request.app.state.identity_service
            digest = actor.session_digest
            selected = identity.store.read_scope(digest) if digest is not None else None
            if selected is None or (
                selected.environment_id, selected.organization_id,
                selected.purpose, selected.policy_version,
            ) != (
                context.environment_id, context.organization_id,
                context.purpose, context.policy_version,
            ):
                raise PermissionError("当前技术运行目录的会话范围已经变化")
            return selected.scope_id, selected.scope_version

        search_refs = sorted({str(ref) for ref in search_ref or ()})
        filters = {
            "project_id": str(project_id) if project_id is not None else None,
            "kind": kind.value if kind is not None else None,
            "execution_state": execution_state.value if execution_state is not None else None,
            "search": search.strip() or None if search is not None else None,
        }
        scope_id, scope_version = current_scope_identity()
        digest = request_digest({
            **filters, "view": "technical-runs", "purpose": context.purpose, "limit": limit,
            "search_ref": search_refs, "scope_id": str(scope_id) if scope_id else None,
        })
        page = cursors.decode_page(cursor, context, digest, scope_version) if cursor else None
        as_of = page.as_of if page is not None else datetime.now(UTC)
        items, summary, total = inspection.technical_directory(
            context, visible_ids, filters, limit, as_of, page, search_refs=search_refs,
        )
        current, current_ids = list_authority(request, include_debug=True)
        if (
            current is None
            or current.model_copy(update={"checked_at": context.checked_at}) != context
            or current_ids != visible_ids
            or current_scope_identity() != (scope_id, scope_version)
        ):
            raise PermissionError("技术运行目录读取期间授权已经变化")
        next_cursor = None
        if len(items) > limit:
            last = items[limit - 1]
            next_cursor = cursors.page(
                context, digest, last.created_at, last.run_id, as_of, scope_version,
            )
        return TechnicalRunPage(
            items=items[:limit], summary=summary, total_count=total,
            as_of=as_of, next_cursor=next_cursor,
        )

    @router.get("/runs/{run_id}", response_model=RunView, operation_id="getRun")
    def get_run(request: Request, run_id: UUID) -> RunView:
        context, snapshot = read_snapshot(request, run_id)
        return personalize(snapshot, context).run

    @router.get(
        "/runs/{run_id}/snapshot", response_model=RunSnapshot, operation_id="getRunSnapshot"
    )
    def get_snapshot(request: Request, run_id: UUID) -> RunSnapshot:
        context, snapshot = read_snapshot(request, run_id)
        return personalize(snapshot, context)

    @router.get("/runs/{run_id}/steps", response_model=StepPage, operation_id="listRunSteps")
    def list_steps(request: Request, run_id: UUID) -> StepPage:
        access = inspection_access(request, run_id)
        return inspection.steps(access.context, run_id, revalidate=access.revalidate)

    @router.get(
        "/runs/{run_id}/steps/{step_id}",
        response_model=StepDetail,
        operation_id="getRunStep",
    )
    def get_step(request: Request, run_id: UUID, step_id: UUID) -> StepDetail:
        access = inspection_access(request, run_id)
        return inspection.step_detail(access.context, run_id, step_id, revalidate=access.revalidate)

    @router.get(
        "/runs/{run_id}/spans", response_model=StepSpanPage, operation_id="listRunStepSpans",
    )
    def list_run_spans(request: Request, run_id: UUID) -> StepSpanPage:
        access = inspection_access(request, run_id)
        return inspection.run_spans(access.context, run_id, revalidate=access.revalidate)

    @router.get(
        "/runs/{run_id}/step-evidence", response_model=StepEvidenceView,
        operation_id="readRunStepEvidence",
    )
    def get_run_step_evidence(
        request: Request, run_id: UUID, step_id: UUID | None = None,
        span_id: Annotated[SpanId | None, Query()] = None,
    ) -> StepEvidenceView:
        access = inspection_access(request, run_id)
        evidence = inspection.step_evidence(
            access.context, run_id, step_id, span_id, revalidate=access.revalidate,
        )
        cursor = cursors.encode(access.context, run_id, UUID(evidence.run.cursor))
        return evidence.model_copy(update={
            "run": evidence.run.model_copy(update={"cursor": cursor}),
        })

    @router.get("/runs/{run_id}/waits", response_model=WaitPage, operation_id="listRunWaits")
    def list_run_waits(request: Request, run_id: UUID) -> WaitPage:
        access = inspection_access(request, run_id)
        return inspection.waits_for_run(access.context, run_id, revalidate=access.revalidate)

    @router.get(
        "/runs/{run_id}/artifacts", response_model=ArtifactPage, operation_id="listRunArtifacts"
    )
    def list_artifacts(request: Request, run_id: UUID) -> ArtifactPage:
        access = inspection_access(request, run_id)
        return inspection.artifacts(access.context, run_id, revalidate=access.revalidate)

    @router.get(
        "/runs/{run_id}/technical", response_model=TechnicalView, operation_id="getRunTechnical"
    )
    def get_technical(
        request: Request, run_id: UUID,
        project_id: UUID | None = None, kind: TechnicalRunKind | None = None,
    ) -> TechnicalView:
        access = inspection_access(request, run_id)
        view = inspection.technical(
            access.context, run_id, revalidate=access.revalidate, project_id=project_id, kind=kind,
        )
        cursor = cursors.encode(access.context, run_id, UUID(view.run.cursor))
        return view.model_copy(update={"run": view.run.model_copy(update={"cursor": cursor})})

    @router.get(
        "/runs/{run_id}/steps/{step_id}/output", response_model=StepOutputView,
        operation_id="readRunStepOutput",
    )
    def read_step_output(
        request: Request, run_id: UUID, step_id: UUID, result_ref: UUID,
    ) -> StepOutputView:
        access = inspection_access(request, run_id)

        def require_result(connection: Connection, object_id: UUID) -> None:
            if direct_decision is None:
                reader = base_authorize(request, object_id, "result.read")
            else:
                decision = direct_decision(request, object_id, "result.read")
                if isinstance(decision, IdentityFailure):
                    if decision.code == "RESOURCE_ACCESS_DENIED":
                        raise IdentityFailure(
                            403, "STEP_OUTPUT_ACCESS_DENIED", "当前没有步骤结果读取权限",
                            decision.recovery_action,
                        )
                    raise decision
                reader = decision
            original = access.context
            if (
                (reader.resource_id, reader.action) != (object_id, "result.read")
                or (reader.environment_id, reader.organization_id, reader.executor_id,
                    reader.purpose, reader.policy_version)
                != (original.environment_id, original.organization_id, original.executor_id,
                    original.purpose, original.policy_version)
            ):
                raise PermissionError("步骤结果授权与原Run范围不一致")
            revalidate_contexts(request, reader)(connection)

        return inspection.step_output(
            access.context, run_id, step_id, result_ref,
            revalidate=access.revalidate, require_result=require_result,
        )

    @router.get(
        "/runs/{run_id}/status-check",
        response_model=StatusCheckView,
        operation_id="checkRunStatus",
    )
    def check_status(request: Request, run_id: UUID) -> StatusCheckView:
        context, snapshot = read_snapshot(request, run_id)
        return inspection.status_check(personalize(snapshot, context))

    @router.get("/waits", response_model=WaitPage, operation_id="listWaits")
    def list_waits(
        request: Request,
        kind: str | None = None,
        status: str | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> WaitPage:
        context, visible_ids = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("等待列表身份范围缺少有效授权")
            return WaitPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        return inspection.waits(context, visible_ids, kind, status, limit, cursor)

    @router.get(
        "/runtime/notifications",
        response_model=NotificationPage,
        operation_id="listRuntimeNotifications",
    )
    def list_notifications(
        request: Request,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> NotificationPage:
        context, visible_ids = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("通知列表身份范围缺少有效授权")
            return NotificationPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        return inspection.notifications(context, visible_ids, limit, cursor)

    @router.get("/triggers", response_model=TriggerPage, operation_id="listTriggers")
    def list_triggers(request: Request) -> TriggerPage:
        context, visible_ids = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("触发器列表身份范围缺少有效授权")
            return TriggerPage(items=[], as_of=datetime.now(UTC))
        return inspection.triggers(context, visible_ids)

    @router.get(
        "/triggers/{node_key}/history",
        response_model=TriggerHistoryPage,
        operation_id="listTriggerStateHistory",
    )
    def trigger_history(
        request: Request,
        node_key: Annotated[str, Path(min_length=1, max_length=128)],
        application_id: UUID,
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> TriggerHistoryPage:
        context, visible_ids = list_authority(request)
        if context is None:
            raise PermissionError("当前范围没有对应的触发器历史")
        return inspection.trigger_history(
            context,
            visible_ids,
            application_id,
            node_key,
            cursors=cursors,
            cursor=cursor,
            limit=limit,
        )

    @router.post(
        "/triggers/{node_key}/state",
        response_model=TriggerView,
        status_code=201,
        operation_id="setTriggerState",
    )
    def set_trigger_state(
        request: Request,
        node_key: Annotated[str, Path(min_length=1, max_length=128)],
        body: TriggerStateInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> TriggerView:
        context = authorize(request, body.application_id, "application.run")
        _, visible_ids = list_authority(request)

        def revalidate_source(connection: Connection, run_id: UUID) -> None:
            source = source_access(request, run_id, "run.read")
            reader = (
                source.context
                if source is not None
                else base_authorize(request, run_id, "run.read")
            )
            if (
                reader.environment_id,
                reader.organization_id,
                reader.executor_id,
                reader.purpose,
                reader.policy_version,
            ) != (
                context.environment_id,
                context.organization_id,
                context.executor_id,
                context.purpose,
                context.policy_version,
            ):
                raise PermissionError("触发器来源与当前应用授权范围不一致")
            if source is not None:
                revalidate_contexts(request, context)(connection)
                source.revalidate(connection)
            else:
                revalidate_contexts(request, context, reader)(connection)

        return inspection.set_trigger_state(
            context,
            body.application_id,
            node_key,
            body.enabled,
            key,
            visible_ids=visible_ids,
            revalidate_source=revalidate_source,
        )

    @router.get("/runtime/summary", response_model=RuntimeSummary, operation_id="getRuntimeSummary")
    def runtime_summary(request: Request) -> RuntimeSummary:
        context, visible_ids = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("运行概览身份范围缺少有效授权")
            return RuntimeSummary(
                total=0, states={}, pending_waits=0, recent_runs=[], as_of=datetime.now(UTC)
            )
        view = inspection.summary(context, visible_ids)
        return view.model_copy(
            update={
                "recent_runs": [
                    item.model_copy(
                        update={"cursor": cursors.encode(context, item.run_id, UUID(item.cursor))}
                    )
                    for item in view.recent_runs
                ]
            }
        )

    @router.post("/runs/{run_id}/cancel", response_model=CancelResult, operation_id="cancelRun")
    def cancel_run(
        request: Request,
        run_id: UUID,
        body: CancelInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CancelResult:
        access = source_access(request, run_id, "run.cancel")
        context = (
            access.context if access is not None else base_authorize(request, run_id, "run.cancel")
        )
        run, changed = service.cancel(
            context,
            run_id,
            int(body.expected_version),
            body.reason,
            key,
            revalidate=access.revalidate if access is not None else None,
        )
        cursor = cursors.encode(context, run_id, UUID(run.cursor))
        return CancelResult(run=run.model_copy(update={"cursor": cursor}), changed=changed)

    def revalidate_contexts(
        request: Request, *contexts: TrustedExecutionContext
    ) -> Callable[[Connection], None]:
        authority = cast(IdentityService, request.app.state.identity_service)
        store = authority.store

        def revalidate(connection: Connection) -> None:
            if isinstance(store, PostgresIdentityStore):
                authenticated = trusted_request_identity(request)
                for context in contexts:
                    require_current_authorization(
                        connection,
                        store,
                        authority,
                        context,
                        context.resource_id,
                        context.action,
                        restricted_locks=True,
                        authenticated_identity=authenticated,
                        read_all_grants=False,
                    )
            else:
                for context in contexts:
                    current = base_authorize(request, context.resource_id, context.action)
                    if current.model_copy(update={"checked_at": context.checked_at}) != context:
                        raise PermissionError("原任务的当前操作授权已经变化")

        return revalidate

    @router.get(
        "/runs/{run_id}/audit",
        response_model=AuditPage,
        operation_id="listRunAuditEvents",
    )
    def list_run_audit(
        request: Request,
        run_id: UUID,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        step_id: UUID | None = None,
        span_id: Annotated[SpanId | None, Query()] = None,
    ) -> AuditPage:
        if span_id is not None and step_id is None:
            raise ValueError("按Span核查审计需要原步骤编号")
        access = inspection_access(request, run_id)
        original = access.context
        reader = base_authorize(request, run_id, "audit.read")
        if (
            original.environment_id,
            original.organization_id,
            original.executor_id,
            original.purpose,
        ) != (reader.environment_id, reader.organization_id, reader.executor_id, reader.purpose):
            raise PermissionError("原任务与审计读取授权范围不一致")
        if audit is None:
            raise LookupError("原任务审计服务尚未配置")
        requested = {"resource": "run.audit", "run_id": str(run_id)}
        if step_id is not None:
            requested["step_id"] = str(step_id)
        if span_id is not None:
            requested["span_id"] = span_id
        filters = request_digest(requested)
        position = cursors.decode_page(cursor, reader, filters) if cursor else None
        as_of = position.as_of if position else datetime.now(UTC)
        before = (position.created_at, position.run_id) if position else None
        scope = RunScope(reader.environment_id, reader.organization_id, run_id)
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            access.revalidate(connection)
            revalidate_contexts(request, reader)(connection)
            service.stream.locked_run(connection, scope)
            if step_id is not None and connection.execute(text("""
                SELECT 1 FROM runtime.step
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND run_id=:run_id AND step_id=:step_id
            """), {**scope.parameters(), "step_id": step_id}).scalar_one_or_none() is None:
                raise LookupError("当前运行没有对应审计步骤")
            items = audit.list_run(
                connection, reader, run_id, as_of, limit + 1, before,
                step_id=step_id, span_id=span_id,
            )
        next_cursor = None
        if len(items) > limit:
            last = items[limit - 1]
            next_cursor = cursors.page(reader, filters, last.occurred_at, last.event_id, as_of)
        return AuditPage(items=items[:limit], next_cursor=next_cursor, as_of=as_of)

    def continuation_contexts(
        request: Request, run_id: UUID
    ) -> tuple[
        TrustedExecutionContext, TrustedExecutionContext, TrustedExecutionContext | None,
        Callable[[Connection], None], tuple[TrustedExecutionContext, ...],
    ]:
        access = source_access(request, run_id, "run.read")
        original = (access.context if access is not None
                    else base_authorize(request, run_id, "run.read"))
        application_id, source_id, kind = service.continuation_targets(original, run_id)
        operation = "application.debug" if kind == "debug" else "application.run"
        executor = base_authorize(request, application_id, operation)
        source = base_authorize(request, source_id, "source_event.read") if source_id else None
        additional: tuple[TrustedExecutionContext, ...] = ()
        if kind == "published":
            run_access = (base_authorize(request, application_id, "run.read")
                          if access is not None else original)
            result_access = base_authorize(request, application_id, "result.read")
            additional = (run_access, result_access)
        if source is not None:
            additional = (*additional, source)
        contexts = (executor, *additional)
        if access is None and kind != "published":
            contexts = (original, *contexts)
        validate_grants = revalidate_contexts(request, *contexts)

        def revalidate(connection: Connection) -> None:
            if access is not None:
                access.revalidate(connection)
            validate_grants(connection)

        return original, executor, source, revalidate, additional

    def original_write_context(
        request: Request, run_id: UUID, wait_id: UUID
    ) -> tuple[TrustedExecutionContext, Callable[[Connection], None]]:
        original = base_authorize(request, run_id, "run.read")
        query = base_authorize(request, wait_id, "wait.reconcile")
        if (
            original.environment_id,
            original.organization_id,
            original.executor_id,
            original.purpose,
        ) != (query.environment_id, query.organization_id, query.executor_id, query.purpose):
            raise PermissionError("原请求核查与当前任务授权范围不一致")
        return original, revalidate_contexts(request, original, query)

    @router.get(
        "/runs/{run_id}/waits/{wait_id}/original-write",
        response_model=OriginalWriteView,
        operation_id="getOriginalWrite",
    )
    def get_original_write(request: Request, run_id: UUID, wait_id: UUID) -> OriginalWriteView:
        context, revalidate = original_write_context(request, run_id, wait_id)
        return service.read_original_write(context, run_id, wait_id, revalidate=revalidate)

    @router.post(
        "/runs/{run_id}/waits/{wait_id}/original-write",
        response_model=OriginalWriteView,
        operation_id="reconcileOriginalWrite",
    )
    def reconcile_original_write(
        request: Request,
        run_id: UUID,
        wait_id: UUID,
        body: ContinueRunInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> OriginalWriteView:
        context, revalidate = original_write_context(request, run_id, wait_id)

        def query_original(wait: WaitResult) -> ExternalResolution | OriginalWriteReceipt | None:
            assert original_write_lookup is not None
            return original_write_lookup(request, context, wait, body.reason.strip(), key)

        return service.reconcile_original_write(
            context,
            run_id,
            wait_id,
            int(body.expected_version),
            body.reason,
            key,
            revalidate=revalidate,
            query_original=query_original if original_write_lookup is not None else None,
        )

    def continuation_view(run: RunView, context: TrustedExecutionContext) -> RunView:
        cursor = cursors.encode(context, run.run_id, UUID(run.cursor))
        return run.model_copy(update={"cursor": cursor})

    def prepare_debug(
        request: Request, connection: Connection, original_scope: RunScope,
        run: dict[str, Any], executor: TrustedExecutionContext,
    ) -> TerminalDebugContinuation:
        if schema_debug is None:
            raise PermissionError("当前环境未配置调试续接服务")
        identity = cast(IdentityService, request.app.state.identity_service)
        return schema_debug.prepare_terminal_workflow(
            connection, original_scope, run, executor, identity,
            workflow_origin(request, connection),
        )

    @router.post(
        "/runs/{run_id}/continuations",
        response_model=RunView,
        status_code=202,
        operation_id="continueRun",
    )
    def continue_run(
        request: Request,
        run_id: UUID,
        body: ContinueRunInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> RunView:
        original, executor, source, revalidate, additional = continuation_contexts(request, run_id)
        fixed: TerminalDebugContinuation | None = None
        model_work: WorkflowModelContinuation | None = None
        request_id = UUID(str(request.state.request_id))

        def authorize_debug(connection: Connection, scope: RunScope, run: dict[str, Any]) -> None:
            nonlocal fixed
            fixed = prepare_debug(request, connection, scope, run, executor)

        def start_debug(connection: Connection, scope: RunScope, run: RunView) -> RunView:
            nonlocal model_work
            if schema_debug is None or fixed is None:
                raise PermissionError("关联调试缺少已核验的原修订")
            model_work = schema_debug.start_terminal_workflow(
                connection, scope, run, fixed, request_id, executor,
            )
            return service.stream.snapshot(connection, scope).run

        def prepare(
            connection: Connection, original_run: dict[str, Any], inputs: CreateRunRequest,
        ) -> PublishedContinuation:
            if published_executor is None or published_workflow_assets is None:
                raise PermissionError("发布工作流续接服务当前不可用")
            launcher = PublishedWorkflowRuns(published_executor, published_workflow_assets(request))
            return launcher.prepare_continuation(
                connection, executor, original_run, inputs, additional,
                workflow_origin(request, connection),
            )
        active = service.continue_run(
            original,
            executor,
            run_id,
            int(body.expected_version),
            body.reason,
            key,
            revalidate=revalidate,
            source_context=source,
            prepare_published=prepare,
            authorize_debug=authorize_debug,
            start_debug=start_debug,
        )
        if model_work is not None:
            work = cast(WorkflowModelContinuation, model_work)
            prepared = cast(TerminalDebugContinuation | None, fixed)
            if schema_debug is None or prepared is None or prepared.model_context is None:
                raise PermissionError("关联调试缺少当前模型授权")
            bind = schema_debug.bind_model_identity
            if bind is None:
                raise PermissionError("关联调试缺少当前模型身份绑定")
            scope = RunScope(active.environment_id, active.organization_id, active.run_id)
            identity = cast(IdentityService, request.app.state.identity_service)
            actor = prepared.model_context

            def revalidate_model(connection: Connection) -> None:
                checked = check_workflow_authority(
                    identity, connection, scope, executor.purpose, prepared.proof.authorities,
                    prepared.origin.authentication, prepared.origin.scope,
                )
                if isinstance(checked, IdentityFailure):
                    raise checked
                if checked is None or (
                    checked.model_copy(update={"checked_at": actor.checked_at}) != actor
                ):
                    raise PermissionError("关联调试模型权限已经变化")

            with bind(prepared.origin.authentication):
                schema_debug.complete_models(work, actor, request_id, revalidate_model)
            with service.engine.begin() as connection:
                set_scope(connection, scope)
                revalidate_model(connection)
                active = service.stream.snapshot(connection, scope).run
        return continuation_view(active, executor)

    @router.get(
        "/runs/{run_id}/continuations",
        response_model=RunView | None,
        operation_id="getRunContinuation",
    )
    def get_continuation(request: Request, run_id: UUID) -> RunView | None:
        original, executor, source, revalidate, _ = continuation_contexts(request, run_id)

        def authorize_debug(connection: Connection, scope: RunScope, run: dict[str, Any]) -> None:
            prepare_debug(request, connection, scope, run, executor)

        active = service.read_continuation(
            original, executor, run_id, revalidate=revalidate, source_context=source,
            authorize_debug=authorize_debug,
        )
        return continuation_view(active, executor) if active is not None else None

    @router.get(
        "/runs/{run_id}/events/cursor", status_code=204, operation_id="validateStreamCursor"
    )
    def validate_cursor(request: Request, run_id: UUID, cursor: str) -> Response:
        context = authorize(request, run_id, "run.read")
        position = cursors.decode(cursor, context, run_id)
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        with service.engine.begin() as connection:
            service.stream.position(connection, scope, position)
        return Response(status_code=204)

    @router.get("/runs/{run_id}/events", operation_id="streamRun")
    def stream_events(
        request: Request,
        run_id: UUID,
        cursor: str | None = None,
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    ) -> EventSourceResponse:
        context = authorize(request, run_id, "run.read")
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        position = cursors.decode(cursor, context, run_id) if cursor is not None else None
        with service.engine.begin() as connection:
            snapshot = service.stream.snapshot(connection, scope)
            if last_event_id is not None:
                row = connection.execute(
                    text(
                        "SELECT cursor FROM runtime.stream_event "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id AND event_id=:event_id"
                    ),
                    {**scope.parameters(), "event_id": UUID(last_event_id)},
                ).scalar_one_or_none()
                if row is None:
                    raise LookupError("原事件位置已经过期")
                if position is not None and position != row:
                    raise CursorMismatch("cursor与Last-Event-ID不属于同一事件位置")
                position = row
            if position is None:
                position = UUID(snapshot.run.cursor)
            service.stream.position(connection, scope, position)

        if not isinstance(position, UUID):
            raise TypeError("持久事件位置格式无效")
        next_position = position

        def read_batch(position: UUID) -> tuple[list[StreamEvent], RunView]:
            with service.engine.begin() as connection:
                return (
                    service.stream.events(connection, scope, position),
                    service.stream.snapshot(connection, scope).run,
                )

        async def generate() -> AsyncGenerator[ServerSentEvent]:
            nonlocal next_position
            current = await run_in_threadpool(authorize, request, run_id, "run.read")
            if (
                current.executor_id != context.executor_id
                or current.policy_version != context.policy_version
            ):
                raise PermissionError("当前流主体或授权版本已经变化")
            yield ServerSentEvent(comment="连接已建立")
            while not await request.is_disconnected():
                current = await run_in_threadpool(authorize, request, run_id, "run.read")
                if (
                    current.executor_id != context.executor_id
                    or current.policy_version != context.policy_version
                ):
                    raise PermissionError("当前流主体或授权版本已经变化")

                events, current_run = await run_in_threadpool(read_batch, next_position)
                for event in events:
                    await run_in_threadpool(authorize, request, run_id, "run.read")
                    data = event.data
                    if data.kind == "resource_changed":
                        await run_in_threadpool(authorize, request, data.object_id, "result.read")
                    elif data.kind == "delta":
                        await run_in_threadpool(authorize, request, data.message_id, "result.read")
                    visible = cursors.event(event, current)
                    yield JSONServerSentEvent(
                        data=visible.model_dump(mode="json"),
                        event=visible.event_type.value,
                        id=str(visible.event_id),
                    )
                    next_position = UUID(event.cursor)
                if not events and current_run.execution_state.value in TERMINAL_STATES:
                    return
                await asyncio.sleep(0.25)

        return EventSourceResponse(
            generate(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        )

    @router.post(
        "/waits/{wait_id}/decisions",
        response_model=WaitDecisionResult,
        status_code=201,
        operation_id="decideWait",
    )
    def decide_wait(
        request: Request,
        wait_id: UUID,
        body: WaitDecisionInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> WaitDecisionResult:
        return decide_registered_wait(request, wait_id, body, key)

    def decide_registered_wait(
        request: Request, wait_id: UUID, body: WaitDecisionInput, key: str,
        *, reason: str | None = None,
    ) -> WaitDecisionResult:
        source = (
            published_authority.authorize_wait(request, wait_id) if published_authority else None
        )
        context = (
            source.context if source is not None else authorize(request, wait_id, "wait.decide")
        )
        revalidate_decider = source.revalidate if source else revalidate_contexts(request, context)
        debug_service = schema_debug or published_executor
        if debug_service is None:
            result = service.decide_wait(
                context, wait_id, body, key, revalidate=revalidate_decider, decision_reason=reason,
            )
            if on_wait_decided is not None:
                on_wait_decided(request, context, wait_id, body, result)
            return result
        identity = cast(IdentityService, request.app.state.identity_service)
        request_id = UUID(str(request.state.request_id))
        proof: WorkflowResumeProof | None = None
        model_context: TrustedExecutionContext | None = None
        model_identity: WorkflowModelIdentity | None = None
        continuation: WorkflowModelContinuation | None = None

        def authorize_origins(
            connection: Connection, scope: RunScope, fixed: WorkflowResumeProof,
            binding: WorkflowModelIdentity | None,
        ) -> TrustedExecutionContext | None:
            decision = check_workflow_authority(
                identity, connection, scope, context.purpose, fixed.authorities,
                binding.authentication if binding is not None else None,
                binding.scope if binding is not None else None,
            )
            if isinstance(decision, IdentityFailure):
                raise decision
            return decision

        def authorize_debug(connection: Connection, scope: RunScope, data: dict[str, Any]) -> None:
            nonlocal proof, model_context, model_identity
            store = identity.store
            if not isinstance(store, PostgresIdentityStore):
                raise TypeError("调试恢复需要持久授权存储")
            proof = WorkflowResumeProof.model_validate(data)
            published = any(item.action == "application.run" for item in proof.authorities)
            if published or any(item.action == "model.call" for item in proof.authorities):
                model_identity = debug_service.read_model_identity(connection, scope)
                if published and model_identity is None:
                    raise PermissionError("原发布工作流缺少发起身份")
            model_context = authorize_origins(connection, scope, proof, model_identity)
            if proof.sample_source is not None:
                source = proof.sample_source
                actor = next((item for item in proof.authorities if (
                    item.resource_id, item.action,
                ) == (source.content_ref, "asset_content.read")), None)
                if actor is None:
                    raise PermissionError("样本来源缺少当前读取授权")
                original = AssetService(
                    service.engine, service.results.registry,
                    original_asset_authorizer(proof.authorities),
                )
                content = original.get_content_in_transaction(
                    connection, actor, source.content_ref, expected_kind="EVALUATION_SAMPLE_INPUT",
                )
                if content.checksum != source.checksum:
                    raise PermissionError("样本来源内容与原执行摘要不一致")

        def resume_debug(
            connection: Connection, scope: RunScope, run: dict[str, Any], wait: WaitResult,
        ) -> None:
            nonlocal continuation
            continuation = debug_service.resume_review(
                connection, scope, run, wait, request_id, model_identity,
            )
            if continuation is not None and (model_identity is None or model_context is None):
                raise PermissionError("原调试缺少当前模型执行身份")

        result = service.decide_wait(
            context, wait_id, body, key, revalidate=revalidate_decider,
            authorize_debug=authorize_debug, resume_debug=resume_debug, decision_reason=reason,
        )
        if continuation is not None:
            fixed, actor, binding = proof, model_context, model_identity
            bind = debug_service.bind_model_identity
            if fixed is None or binding is None or actor is None or bind is None:
                raise PermissionError("原调试缺少当前模型执行身份")
            lease = continuation.work.lease
            scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)

            def revalidate(connection: Connection) -> None:
                current = authorize_origins(connection, scope, fixed, binding)
                if current is None or (
                    current.model_copy(update={"checked_at": actor.checked_at}) != actor
                ):
                    raise PermissionError("原调试模型执行权限已经变化")

            with bind(binding.authentication):
                debug_service.complete_models(continuation, actor, request_id, revalidate)
        if on_wait_decided is not None:
            on_wait_decided(request, context, wait_id, body, result)
        return result

    if application is not None:
        application.state.decide_registered_wait = decide_registered_wait

    @router.get("/results/{result_ref}", operation_id="readResult")
    def read_result(request: Request, result_ref: UUID) -> ControlledResult:
        if source_authorities:
            scope_hint, direct_ids = base_list_authority(request)
            if scope_hint is None and direct_ids:
                raise PermissionError("直接结果范围缺少有效Run授权")
            with service.engine.begin() as connection:
                matches = [
                    result
                    for source in source_authorities
                    if (
                        result := source.result_access(
                            request, connection, result_ref, scope_hint=scope_hint
                        )
                    )
                    is not None
                ]
                if len(matches) > 1:
                    raise ValueError("原结果存在多个来源授权登记")
                if matches:
                    original = matches[0]
                    if (
                        original.result.result_ref != str(result_ref)
                        or original.access.context.action != "run.read"
                    ):
                        raise PermissionError("来源结果与原引用或读取权限不一致")
                    original.access.revalidate(connection)
                    return original.result
        context, visible_ids = list_authority(request)
        if context is None:
            raise PermissionError("当前主体没有可读取的Run范围")
        with service.engine.begin() as connection:
            set_scope(
                connection, RunScope(context.environment_id, context.organization_id, UUID(int=0))
            )
            row = (
                connection.execute(
                    text(
                        "SELECT run_id,object_id FROM runtime.result "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND result_ref=:result_ref"
                    ),
                    {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "result_ref": result_ref,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise LookupError("当前范围没有对应结果")
            run_id, object_id = row["run_id"], row["object_id"]
        if run_id not in visible_ids:
            raise PermissionError("当前结果所属Run不在有效授权范围")
        run_context = authorize(request, run_id, "run.read")
        result_context = authorize(request, object_id, "result.read")
        scope = RunScope(run_context.environment_id, run_context.organization_id, run_id)
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            authority = cast(IdentityService, request.app.state.identity_service)
            if isinstance(authority.store, PostgresIdentityStore):
                authenticated = trusted_request_identity(request)
                for current in (run_context, result_context):
                    require_current_authorization(
                        connection,
                        authority.store,
                        authority,
                        current,
                        current.resource_id,
                        current.action,
                        restricted_locks=True,
                        authenticated_identity=authenticated,
                    )
            else:
                authorize(request, run_id, "run.read")
                authorize(request, object_id, "result.read")
            return service.results.read(connection, scope, result_ref)

    return router
