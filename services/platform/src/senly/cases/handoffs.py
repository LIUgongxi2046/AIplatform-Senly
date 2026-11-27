from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import MetaData, Table, insert, select, text

from senly.cases.notifications import CaseNotifications
from senly.cases.reader import CaseReader
from senly.contracts.case_models import HandoffCreateInput, HandoffView
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

INPUT_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/HandoffCreateInput"
VIEW_SCHEMA = "urn:senly:lld:cases:1.0.0#/$defs/HandoffView"
OPERATION = "createHandoff"
type CreateAuthority = Callable[
    [Request, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]


class CaseHandoffs:
    def __init__(
        self,
        reader: CaseReader,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        on_handoff_created: Callable[[TrustedExecutionContext, HandoffView], None] | None = None,
    ) -> None:
        if policies.mode != reader.authority.settings.mode:
            raise ValueError("事项审计政策与当前运行环境不一致")
        reader.schemas.require_schema_references([INPUT_SCHEMA, VIEW_SCHEMA])
        self.reader = reader
        self.audit = audit
        self.policies = policies
        self.on_handoff_created = on_handoff_created
        self.notifications = CaseNotifications(reader.engine)
        metadata = MetaData(schema="cases")
        self.command = Table("command", metadata, autoload_with=reader.engine)
        self.revision = Table("resource_revision", metadata, autoload_with=reader.engine)

    def create(
        self,
        request: HandoffCreateInput,
        key: str,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> HandoffView:
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        self.reader.schemas.validate_reference(INPUT_SCHEMA, request.model_dump(mode="json"))
        digest = parameter_digest(request.model_dump(mode="json"))
        scope = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
        }
        case = self.reader.tables["cases"]
        store = self.reader.store
        with self.reader.engine.begin() as connection:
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
                store,
                self.reader.authority,
                context,
                context.organization_id,
                "handoff.create",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            lock_key = parameter_digest(
                {
                    **{name: str(value) for name, value in scope.items()},
                    "executor_id": str(context.executor_id),
                    "operation": OPERATION,
                    "key": key,
                }
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": lock_key},
            )
            parent = (
                connection.execute(
                    select(case)
                    .where(
                        case.c.environment_id == context.environment_id,
                        case.c.organization_id == context.organization_id,
                        case.c.case_id == request.case_id,
                        case.c.purpose == context.purpose,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if parent is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应事项")
            prior = (
                connection.execute(
                    select(self.command).where(
                        self.command.c.environment_id == context.environment_id,
                        self.command.c.organization_id == context.organization_id,
                        self.command.c.executor_id == context.executor_id,
                        self.command.c.operation == OPERATION,
                        self.command.c.idempotency_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "原请求对应不同交接")
                return HandoffView.model_validate(prior["response"])
            if parent["status"] in {"Completed", "Cancelled"}:
                raise IdentityFailure(409, "CASE_STATE_CONFLICT", "终态事项不能新增交接")
            connection.execute(
                text("SELECT identity.lock_principal(:environment,:principal)"),
                {"environment": context.environment_id, "principal": request.receiver_id},
            ).scalar_one()
            now = datetime.now(UTC)
            receiver = connection.execute(
                select(store.principal.c.enabled).where(
                    store.principal.c.environment_id == context.environment_id,
                    store.principal.c.principal_id == request.receiver_id,
                )
            ).scalar_one_or_none()
            membership = connection.execute(
                select(store.membership.c.principal_id).where(
                    store.membership.c.environment_id == context.environment_id,
                    store.membership.c.organization_id == context.organization_id,
                    store.membership.c.principal_id == request.receiver_id,
                    store.membership.c.valid_from <= now,
                    (store.membership.c.valid_until.is_(None))
                    | (store.membership.c.valid_until > now),
                )
            ).first()
            if receiver is not True or membership is None:
                raise IdentityFailure(
                    403, "HANDOFF_RECEIVER_UNAVAILABLE", "接收人当前身份或组织无效"
                )
            policy = self.policies.current(context)
            if (
                policy.environment_id != context.environment_id
                or policy.organization_id != context.organization_id
                or not policy.source_ref.strip()
                or not policy.valid_from <= now < policy.valid_until
            ):
                raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
            handoff_id = uuid4()
            view = HandoffView(
                **scope,
                handoff_id=handoff_id,
                version="1",
                created_at=now,
                created_by=context.executor_id,
                updated_at=now,
                case_id=request.case_id,
                sender_id=context.executor_id,
                receiver_id=request.receiver_id,
                receiver_role=request.receiver_role,
                scope_ref=request.scope_ref,
                deadline_at=request.deadline_at.astimezone(UTC),
                status="AwaitingReceipt",
                reason=request.reason,
                result_refs=request.result_refs,
                received_at=None,
                decision_ref=None,
            )
            payload = view.model_dump(mode="json")
            self.reader.schemas.validate_reference(VIEW_SCHEMA, payload)
            connection.execute(
                insert(self.reader.tables["handoffs"]).values(
                    **{**view.model_dump(), "version": 1, "work_item_id": None}
                )
            )
            connection.execute(
                insert(self.revision).values(
                    **scope,
                    case_id=request.case_id,
                    resource_kind="handoff",
                    resource_id=handoff_id,
                    version=1,
                    payload=payload,
                    actor_id=context.executor_id,
                    recorded_at=now,
                )
            )
            connection.execute(
                insert(self.command).values(
                    **scope,
                    command_id=uuid4(),
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                    case_id=request.case_id,
                    executor_id=context.executor_id,
                    operation=OPERATION,
                    idempotency_key=key,
                    parameter_hash=digest,
                    resource_id=handoff_id,
                    result_version=1,
                    response=payload,
                )
            )
            event_id = uuid4()
            evidence = dict.fromkeys(
                [policy.source_ref, *(reference.root for reference in request.result_refs)]
            )
            self.audit.append(
                connection,
                context,
                AuditEventDraft(
                    event_id=event_id,
                    resource_id=handoff_id,
                    event_type=OPERATION,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=now,
                    object_ref="urn:senly:cases:handoff:" + str(handoff_id),
                    object_version="1",
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=reference) for reference in evidence],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            self.notifications.enqueue_handoff(
                connection,
                context,
                view,
                int(parent["version"]),
                parent["owner_id"],
                event_id,
                OPERATION,
            )
        if self.on_handoff_created is not None:
            self.on_handoff_created(context, view)
        return view


def install_handoff_creation(
    application: FastAPI, service: CaseHandoffs, authorize: CreateAuthority
) -> None:
    router = APIRouter()

    @router.post(
        "/api/v1/handoffs",
        status_code=201,
        response_model=HandoffView,
        operation_id=OPERATION,
        openapi_extra={"x-permission": "handoff.create"},
    )
    def create(
        body: HandoffCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> HandoffView:
        authenticated, context = authorize(request, credentials)
        view = service.create(body, key, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    application.include_router(router)
