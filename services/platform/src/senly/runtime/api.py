import asyncio
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sse_starlette import EventSourceResponse, JSONServerSentEvent, ServerSentEvent
from starlette.concurrency import run_in_threadpool

from senly.contracts.core_models import ControlledResult, WaitDecisionInput, WaitDecisionResult
from senly.contracts.models import (
    CreateRunRequest,
    ErrorEnvelope,
    RecoveryAction,
    RunSnapshot,
    RunState,
    RunView,
    StreamEvent,
)
from senly.identity.models import TrustedExecutionContext

from .cursors import CursorCodec
from .errors import CursorMismatch, CursorUnavailable, IdempotencyConflict, VersionConflict
from .lifecycle import TERMINAL_STATES
from .results import RunScope, set_scope
from .service import RunService, request_digest

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type ListAuthority = Callable[[Request], tuple[TrustedExecutionContext | None, list[UUID]]]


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


def install_runtime(
    application: FastAPI,
    service: RunService,
    authorize: Authorize,
    cursors: CursorCodec,
    list_authority: ListAuthority,
) -> None:
    if service.mode != application.state.identity_service.settings.mode:
        raise ValueError("运行服务与可信身份入口的环境模式不一致")
    errors = {
        VersionConflict: (409, "VERSION_CONFLICT", "当前Run版本已经变化"),
        IdempotencyConflict: (409, "IDEMPOTENCY_CONFLICT", "原请求标识对应不同内容"),
        CursorMismatch: (400, "CURSOR_MISMATCH", "事件位置与游标不一致"),
        CursorUnavailable: (410, "CURSOR_EXPIRED", "事件游标已经失效，需要重新读取快照"),
        PermissionError: (403, "RESOURCE_DENIED", "当前主体没有所需资源权限"),
        LookupError: (404, "RESOURCE_UNAVAILABLE", "当前范围没有对应资源"),
        ValueError: (422, "INVALID_RUNTIME_INPUT", "请求不满足当前格式或业务条件"),
        IntegrityError: (409, "PERSISTENCE_CONFLICT", "持久记录存在版本或范围冲突"),
    }

    async def runtime_error(request: Request, error: Exception) -> JSONResponse:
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
    application.include_router(build_router(service, authorize, cursors, list_authority))


def build_router(
    service: RunService, authorize: Authorize, cursors: CursorCodec, list_authority: ListAuthority
) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    def personalize(snapshot: RunSnapshot, context: TrustedExecutionContext) -> RunSnapshot:
        cursor = cursors.encode(context, snapshot.run.run_id, UUID(snapshot.run.cursor))
        return snapshot.model_copy(
            update={"run": snapshot.run.model_copy(update={"cursor": cursor})}
        )

    @router.post("/runs", response_model=RunView, status_code=202, operation_id="createRun")
    def create_run(
        request: Request,
        body: CreateRunRequest,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> RunView:
        context = authorize(request, body.application_id, "application.run")
        resume_context = None
        if body.resumed_from_run_id is not None:
            resume_context = authorize(request, body.resumed_from_run_id, "run.read")
        parent_context = None
        if body.parent_run_id is not None:
            parent_context = authorize(request, body.parent_run_id, "run.read")
        run = service.create(context, body, key, resume_context, parent_context)
        return run.model_copy(
            update={"cursor": cursors.encode(context, run.run_id, UUID(run.cursor))}
        )

    @router.get("/runs", response_model=RunPage, operation_id="listRuns")
    def list_runs(
        request: Request,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        execution_state: RunState | None = None,
        project_id: UUID | None = None,
        application_id: UUID | None = None,
        parent_run_id: UUID | None = None,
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
            current = authorize(request, row["run_id"], "run.read")
            items.append(personalize(service.get(current, row["run_id"]), current).run)
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(context, digest, last["created_at"], last["run_id"], as_of)
        return RunPage(items=items, next_cursor=next_cursor, as_of=as_of)

    @router.get("/runs/{run_id}", response_model=RunView, operation_id="getRun")
    def get_run(request: Request, run_id: UUID) -> RunView:
        context = authorize(request, run_id, "run.read")
        return personalize(service.get(context, run_id), context).run

    @router.get(
        "/runs/{run_id}/snapshot", response_model=RunSnapshot, operation_id="getRunSnapshot"
    )
    def get_snapshot(request: Request, run_id: UUID) -> RunSnapshot:
        context = authorize(request, run_id, "run.read")
        return personalize(service.get(context, run_id), context)

    @router.post("/runs/{run_id}/cancel", response_model=CancelResult, operation_id="cancelRun")
    def cancel_run(
        request: Request,
        run_id: UUID,
        body: CancelInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CancelResult:
        context = authorize(request, run_id, "run.cancel")
        run, changed = service.cancel(context, run_id, int(body.expected_version), body.reason, key)
        cursor = cursors.encode(context, run_id, UUID(run.cursor))
        return CancelResult(run=run.model_copy(update={"cursor": cursor}), changed=changed)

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
        context = authorize(request, wait_id, "wait.decide")
        return service.decide_wait(context, wait_id, body, key)

    @router.get("/results/{result_ref}", operation_id="readResult")
    def read_result(request: Request, result_ref: UUID) -> ControlledResult:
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
        authorize(request, object_id, "result.read")
        scope = RunScope(run_context.environment_id, run_context.organization_id, run_id)
        with service.engine.begin() as connection:
            return service.results.read(connection, scope, result_ref)

    return router
