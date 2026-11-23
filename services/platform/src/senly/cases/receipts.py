from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import MetaData, Table, insert, select, text, update

from senly.cases.reader import ReadAuthority
from senly.cases.work_items import CaseWorkItems
from senly.contracts.case_models import AcceptResourceInput, ReturnResourceInput, WorkItemView
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext

INPUT_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/AcceptResourceInput"
RETURN_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/ReturnResourceInput"
VIEW_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/WorkItemView"
OPERATION = "acceptWorkItem"
RETURN_OPERATION = "returnWorkItem"


class WorkItemReceipts:
    def __init__(self, work_items: CaseWorkItems) -> None:
        work_items.reader.schemas.require_schema_references(
            [INPUT_SCHEMA, RETURN_SCHEMA, VIEW_SCHEMA]
        )
        self.work_items = work_items
        self.dependencies = Table(
            "work_dependency", MetaData(schema="cases"), autoload_with=work_items.reader.engine
        )

    def accept(
        self,
        item_id: UUID,
        request: AcceptResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> WorkItemView:
        return self._decide(
            OPERATION, item_id, request, key, expected_version, authenticated, context
        )

    def return_item(
        self,
        item_id: UUID,
        request: ReturnResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> WorkItemView:
        return self._decide(
            RETURN_OPERATION, item_id, request, key, expected_version, authenticated, context
        )

    def _decide(
        self,
        operation: Literal["acceptWorkItem", "returnWorkItem"],
        item_id: UUID,
        request: AcceptResourceInput | ReturnResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> WorkItemView:
        if expected_version is None:
            raise IdentityFailure(428, "WORK_ITEM_VERSION_REQUIRED", "处理需要当前If-Match版本")
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        service = self.work_items
        reader = service.reader
        accepting = operation == OPERATION
        action = "work_item.accept" if accepting else "work_item.return"
        next_status = "InProgress" if accepting else "AwaitingAssignment"
        document = request.model_dump(mode="json")
        reader.schemas.validate_reference(INPUT_SCHEMA if accepting else RETURN_SCHEMA, document)
        digest = parameter_digest(
            {"resource_id": str(item_id), "expected_version": expected_version, "input": document}
        )
        scope = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
        }
        item = reader.tables["work-items"]
        parent = reader.tables["cases"]
        with reader.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                },
            )
            require_current_authorization(
                connection,
                reader.store,
                reader.authority,
                context,
                item_id,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            lock_key = parameter_digest(
                {
                    **{name: str(value) for name, value in scope.items()},
                    "executor_id": str(context.executor_id),
                    "operation": operation,
                    "key": key,
                }
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": lock_key},
            )
            condition = (
                (item.c.environment_id == context.environment_id)
                & (item.c.organization_id == context.organization_id)
                & (item.c.work_item_id == item_id)
            )
            case_id = connection.scalar(select(item.c.case_id).where(condition))
            if case_id is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应岗位任务")
            # 同一事项始终按照父事项、岗位任务的顺序取得行锁。
            case = (
                connection.execute(
                    select(parent)
                    .where(
                        parent.c.environment_id == context.environment_id,
                        parent.c.organization_id == context.organization_id,
                        parent.c.case_id == case_id,
                        parent.c.purpose == context.purpose,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if case is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前用途没有对应事项")
            current = (
                connection.execute(select(item).where(condition).with_for_update()).mappings().one()
            )
            if current["owner_id"] != context.executor_id:
                raise IdentityFailure(
                    403, "WORK_ITEM_RECEIVER_REQUIRED", "岗位任务需要当前责任人处理"
                )
            prior = (
                connection.execute(
                    select(service.command).where(
                        service.command.c.environment_id == context.environment_id,
                        service.command.c.organization_id == context.organization_id,
                        service.command.c.executor_id == context.executor_id,
                        service.command.c.operation == operation,
                        service.command.c.idempotency_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(
                        409, "IDEMPOTENCY_CONFLICT", "原请求对应不同处理内容或版本"
                    )
                return WorkItemView.model_validate(prior["response"])
            if str(current["version"]) != expected_version:
                raise IdentityFailure(409, "WORK_ITEM_VERSION_CONFLICT", "岗位任务版本已经变化")
            if case["status"] in {"Completed", "Cancelled"}:
                raise IdentityFailure(409, "CASE_STATE_CONFLICT", "终态事项不能处理岗位任务")
            allowed = {"AwaitingReceipt"} if accepting else {"AwaitingReceipt", "InProgress"}
            if current["status"] not in allowed:
                raise IdentityFailure(409, "WORK_ITEM_STATE_CONFLICT", "当前岗位任务状态不允许处理")
            if accepting:
                predecessor = item.alias("predecessor")
                unfinished = connection.execute(
                    select(predecessor.c.work_item_id)
                    .join(
                        self.dependencies,
                        (predecessor.c.environment_id == self.dependencies.c.environment_id)
                        & (predecessor.c.organization_id == self.dependencies.c.organization_id)
                        & (predecessor.c.case_id == self.dependencies.c.case_id)
                        & (predecessor.c.work_item_id == self.dependencies.c.predecessor_id),
                    )
                    .where(
                        self.dependencies.c.environment_id == context.environment_id,
                        self.dependencies.c.organization_id == context.organization_id,
                        self.dependencies.c.case_id == case_id,
                        self.dependencies.c.work_item_id == item_id,
                        predecessor.c.status != "Completed",
                    )
                    .limit(1)
                ).first()
                if unfinished is not None:
                    raise IdentityFailure(
                        409, "WORK_ITEM_DEPENDENCY_PENDING", "顺序前置岗位任务尚未完成"
                    )
            now = datetime.now(UTC)
            policy = service.policies.current(context)
            if (
                policy.environment_id != context.environment_id
                or policy.organization_id != context.organization_id
                or not policy.source_ref.strip()
                or not policy.valid_from <= now < policy.valid_until
            ):
                raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
            values = {
                name: current[name].astimezone(UTC)
                if isinstance(current[name], datetime)
                else current[name]
                for name in WorkItemView.model_fields
            }
            version = int(current["version"]) + 1
            values.update(version=str(version), updated_at=now, status=next_status)
            view = WorkItemView.model_validate(values)
            payload = view.model_dump(mode="json")
            reader.schemas.validate_reference(VIEW_SCHEMA, payload)
            receipt_id = uuid4()
            connection.execute(
                update(item)
                .where(condition)
                .values(version=version, updated_at=now, status=next_status, receipt_ref=receipt_id)
            )
            connection.execute(
                insert(service.revision).values(
                    **scope,
                    case_id=case_id,
                    resource_kind="work_item",
                    resource_id=item_id,
                    version=version,
                    payload={
                        **payload,
                        "acceptance" if accepting else "return_request": document,
                        "receipt_ref": str(receipt_id),
                    },
                    actor_id=context.executor_id,
                    recorded_at=now,
                )
            )
            connection.execute(
                insert(service.command).values(
                    **scope,
                    command_id=uuid4(),
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                    case_id=case_id,
                    executor_id=context.executor_id,
                    operation=operation,
                    idempotency_key=key,
                    parameter_hash=digest,
                    resource_id=item_id,
                    result_version=version,
                    response=payload,
                )
            )
            evidence = dict.fromkeys(
                [policy.source_ref, *(reference.root for reference in request.result_refs)]
            )
            service.audit.append(
                connection,
                context,
                AuditEventDraft(
                    event_id=receipt_id,
                    resource_id=item_id,
                    event_type=operation,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=now,
                    object_ref="urn:senly:cases:work-item:" + str(item_id),
                    object_version=str(version),
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=reference) for reference in evidence],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            service.notifications.enqueue_work_item(
                connection,
                context,
                view,
                int(case["version"]),
                case["owner_id"],
                receipt_id,
                operation,
            )
            return view


def install_work_item_receipts(
    application: FastAPI, service: WorkItemReceipts, authorize: ReadAuthority
) -> None:
    router = APIRouter()

    @router.post(
        "/api/v1/work-items/{id}/accept",
        response_model=WorkItemView,
        operation_id=OPERATION,
        openapi_extra={"x-permission": "work_item.accept"},
    )
    def accept(
        id: UUID,
        body: AcceptResourceInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        if_match: Annotated[
            str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
        ] = None,
    ) -> WorkItemView:
        authenticated, context = authorize(request, id, "work_item.accept", credentials)
        expected = None if if_match is None else if_match[1:-1]
        view = service.accept(id, body, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    @router.post(
        "/api/v1/work-items/{id}/return",
        response_model=WorkItemView,
        operation_id=RETURN_OPERATION,
        openapi_extra={"x-permission": "work_item.return"},
    )
    def return_item(
        id: UUID,
        body: ReturnResourceInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        if_match: Annotated[
            str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
        ] = None,
    ) -> WorkItemView:
        authenticated, context = authorize(request, id, "work_item.return", credentials)
        expected = None if if_match is None else if_match[1:-1]
        view = service.return_item(id, body, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    application.include_router(router)
