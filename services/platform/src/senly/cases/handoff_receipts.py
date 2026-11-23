from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import insert, select, text, update

from senly.cases.handoffs import CaseHandoffs
from senly.cases.reader import ReadAuthority
from senly.contracts.case_models import AcceptResourceInput, HandoffView, ReturnResourceInput
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext

INPUT_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/AcceptResourceInput"
RETURN_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/ReturnResourceInput"
VIEW_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/HandoffView"
OPERATION = "acceptHandoff"
RETURN_OPERATION = "returnHandoff"


class HandoffReceipts:
    def __init__(self, handoffs: CaseHandoffs) -> None:
        handoffs.reader.schemas.require_schema_references(
            [INPUT_SCHEMA, RETURN_SCHEMA, VIEW_SCHEMA]
        )
        self.handoffs = handoffs

    def accept(
        self,
        handoff_id: UUID,
        request: AcceptResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> HandoffView:
        return self._decide(
            OPERATION, handoff_id, request, key, expected_version, authenticated, context
        )

    def return_handoff(
        self,
        handoff_id: UUID,
        request: ReturnResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> HandoffView:
        return self._decide(
            RETURN_OPERATION, handoff_id, request, key, expected_version, authenticated, context
        )

    def _decide(
        self,
        operation: Literal["acceptHandoff", "returnHandoff"],
        handoff_id: UUID,
        request: AcceptResourceInput | ReturnResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> HandoffView:
        if expected_version is None:
            raise IdentityFailure(428, "HANDOFF_VERSION_REQUIRED", "处理需要当前If-Match版本")
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        service = self.handoffs
        reader = service.reader
        accepting = operation == OPERATION
        action = "handoff.accept" if accepting else "handoff.return"
        next_status = "Accepted" if accepting else "Returned"
        document = request.model_dump(mode="json")
        reader.schemas.validate_reference(INPUT_SCHEMA if accepting else RETURN_SCHEMA, document)
        digest = parameter_digest(
            {
                "resource_id": str(handoff_id),
                "expected_version": expected_version,
                "input": document,
            }
        )
        scope = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
        }
        handoff = reader.tables["handoffs"]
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
                handoff_id,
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
                (handoff.c.environment_id == context.environment_id)
                & (handoff.c.organization_id == context.organization_id)
                & (handoff.c.handoff_id == handoff_id)
            )
            case_id = connection.scalar(select(handoff.c.case_id).where(condition))
            if case_id is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应交接")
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
                connection.execute(select(handoff).where(condition).with_for_update()).mappings().one()
            )
            if current["receiver_id"] != context.executor_id:
                raise IdentityFailure(403, "HANDOFF_RECEIVER_REQUIRED", "交接需要接收人处理")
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
                return HandoffView.model_validate(prior["response"])
            if str(current["version"]) != expected_version:
                raise IdentityFailure(409, "HANDOFF_VERSION_CONFLICT", "交接版本已经变化")
            if case["status"] in {"Completed", "Cancelled"}:
                raise IdentityFailure(409, "CASE_STATE_CONFLICT", "终态事项不能处理交接")
            if current["status"] != "AwaitingReceipt":
                raise IdentityFailure(409, "HANDOFF_STATE_CONFLICT", "当前交接状态不允许处理")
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
                for name in HandoffView.model_fields
            }
            version = int(current["version"]) + 1
            decision_id = uuid4()
            values.update(
                version=str(version),
                updated_at=now,
                status=next_status,
                received_at=now if accepting else None,
                decision_ref=decision_id,
            )
            view = HandoffView.model_validate(values)
            payload = view.model_dump(mode="json")
            reader.schemas.validate_reference(VIEW_SCHEMA, payload)
            connection.execute(
                update(handoff)
                .where(condition)
                .values(
                    version=version,
                    updated_at=now,
                    status=next_status,
                    received_at=now if accepting else None,
                    decision_ref=decision_id,
                )
            )
            connection.execute(
                insert(service.revision).values(
                    **scope,
                    case_id=case_id,
                    resource_kind="handoff",
                    resource_id=handoff_id,
                    version=version,
                    payload={
                        **payload,
                        "acceptance" if accepting else "return_request": document,
                        "decision_ref": str(decision_id),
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
                    resource_id=handoff_id,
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
                    event_id=decision_id,
                    resource_id=handoff_id,
                    event_type=operation,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=now,
                    object_ref="urn:senly:cases:handoff:" + str(handoff_id),
                    object_version=str(version),
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=reference) for reference in evidence],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            service.notifications.enqueue_handoff(
                connection,
                context,
                view,
                int(case["version"]),
                case["owner_id"],
                decision_id,
                operation,
            )
            return view


def install_handoff_receipts(
    application: FastAPI, service: HandoffReceipts, authorize: ReadAuthority
) -> None:
    router = APIRouter()

    @router.post(
        "/api/v1/handoffs/{id}/accept",
        response_model=HandoffView,
        operation_id=OPERATION,
        openapi_extra={"x-permission": "handoff.accept"},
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
    ) -> HandoffView:
        authenticated, context = authorize(request, id, "handoff.accept", credentials)
        expected = None if if_match is None else if_match[1:-1]
        view = service.accept(id, body, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    @router.post(
        "/api/v1/handoffs/{id}/return",
        response_model=HandoffView,
        operation_id=RETURN_OPERATION,
        openapi_extra={"x-permission": "handoff.return"},
    )
    def return_handoff(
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
    ) -> HandoffView:
        authenticated, context = authorize(request, id, "handoff.return", credentials)
        expected = None if if_match is None else if_match[1:-1]
        view = service.return_handoff(id, body, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    application.include_router(router)
