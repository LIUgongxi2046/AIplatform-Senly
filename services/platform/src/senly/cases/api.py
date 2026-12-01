from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy import MetaData, Table, insert, select, text, update
from sqlalchemy.engine import Connection, RowMapping

from senly.cases.completion import CompletionFacts, assert_can_complete
from senly.cases.modes import (
    CASE_TYPES,
    FinanceDisposal,
    FinanceProfile,
    HrProfile,
    HrStage,
    LegalProfile,
    LegalSignature,
    ModeError,
    ProfileModel,
    ResourcePlanProfile,
    next_status,
    signatures_complete,
)
from senly.cases.notification_center import (
    CaseNotificationCenter,
    DeliveryUncertain,
    NotificationTransport,
)
from senly.cases.notifications import CaseNotifications
from senly.cases.reader import CaseReader
from senly.cases.schemas import (
    DELIVERY_TITLES,
    EVENT_BY_OPERATION,
    EVENT_TITLES,
    BodyInput,
    CaseAssignInput,
    CaseOpenRequest,
    CaseWorkbenchView,
    CaseWorkItemSpec,
    CountersignInput,
    DecisionInput,
    DisposalInput,
    Mutation,
    Mutator,
    NotificationPage,
    NotificationView,
    ReceiptInput,
    StageInput,
    TimelineEntry,
)
from senly.cases.schemas import assign as _assign
from senly.cases.schemas import case_view as _case_view
from senly.cases.schemas import decision_record as _decision_record
from senly.cases.schemas import handoff_view as _handoff_view
from senly.cases.schemas import profile as _profile
from senly.cases.schemas import project_state as _project_state
from senly.cases.schemas import utc as _utc
from senly.cases.schemas import validated as _validated
from senly.cases.schemas import work_item_view as _work_item_view
from senly.cases.work_item_completions import WorkItemCompletions
from senly.contracts.case_models import (
    AcceptResourceInput,
    Authority,
    BusinessState,
    CaseView,
    CompleteResourceInput,
    HandoffView,
    ReopenResourceInput,
    ReturnResourceInput,
    WorkItemView,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

__all__ = [
    "Authorize",
    "BodyInput",
    "CaseAssignInput",
    "CaseNotificationCenter",
    "CaseOpenRequest",
    "CaseWorkbench",
    "CaseWorkbenchView",
    "CaseWorkItemSpec",
    "CountersignInput",
    "DELIVERY_TITLES",
    "DecisionInput",
    "DeliveryUncertain",
    "DisposalInput",
    "EVENT_BY_OPERATION",
    "EVENT_TITLES",
    "Mutation",
    "Mutator",
    "NotificationPage",
    "NotificationTransport",
    "NotificationView",
    "ReceiptInput",
    "StageInput",
    "TimelineEntry",
    "WorkItemCompletions",
    "install_case_api",
]


class CaseWorkbench:
    def __init__(
        self, reader: CaseReader, audit: AuditStore, policies: RetentionPolicySource
    ) -> None:
        if policies.mode != reader.authority.settings.mode:
            raise ValueError("事项审计政策与当前运行环境不一致")
        self.reader = reader
        self.audit = audit
        self.policies = policies
        self.notifications = CaseNotifications(reader.engine)
        metadata = MetaData(schema="cases")
        self.command = Table("command", metadata, autoload_with=reader.engine)
        self.revision = Table("resource_revision", metadata, autoload_with=reader.engine)
        self.dependency = Table("work_dependency", metadata, autoload_with=reader.engine)
        self.events = Table("business_event", metadata, autoload_with=reader.engine)
        self.outbox = Table("notification_outbox", metadata, autoload_with=reader.engine)

    def create(
        self,
        request: CaseOpenRequest,
        key: str,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        if request.profile.mode != request.mode:
            raise IdentityFailure(422, "CASE_MODE_MISMATCH", "工作模式与事项档案不一致")
        scope = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
        }
        case_type = CASE_TYPES[request.mode]
        profile = request.profile
        digest = parameter_digest(request.model_dump(mode="json"))
        case_table = self.reader.tables["cases"]
        store = self.reader.store
        with self.reader.engine.begin() as connection:
            self._set_scope(connection, context)
            require_current_authorization(
                connection,
                store,
                self.reader.authority,
                context,
                context.organization_id,
                "case.create",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            lock_key = parameter_digest(
                {
                    **{name: str(value) for name, value in scope.items()},
                    "executor_id": str(context.executor_id),
                    "operation": "createCase",
                    "key": key,
                }
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": lock_key},
            )
            prior = self._prior_command(connection, context, "createCase", key)
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "原请求对应不同事项")
                return _case_view(prior["response"], [])
            existing = (
                connection.execute(
                    select(case_table).where(
                        case_table.c.environment_id == context.environment_id,
                        case_table.c.organization_id == context.organization_id,
                        case_table.c.case_type == case_type,
                        case_table.c.business_key == request.business_key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if existing["status"] in {"Completed", "Cancelled"}:
                    raise IdentityFailure(
                        409, "CASE_BUSINESS_KEY_CLOSED", "原业务键事项已经结束，需要重新开启"
                    )
                if existing["title"] != request.title:
                    raise IdentityFailure(409, "CASE_BUSINESS_KEY_CONFLICT", "业务键对应不同事项")
                return _case_view(existing, self._run_ids(connection, existing["case_id"], context))
            now = datetime.now(UTC)
            self._require_member(connection, request.owner_id, context, now)
            policy = self._policy(context, now)
            case_id = uuid4()
            state = {
                "authority": "PLATFORM_CASE",
                "object_id": str(case_id),
                "state": "AwaitingAssignment",
                "version": "1",
                "evidence_refs": list(request.source_refs),
                "not_applicable_reason": None,
                "profile": profile.model_dump(mode="json"),
            }
            row = {
                **scope,
                "case_id": case_id,
                "version": 1,
                "created_at": now,
                "created_by": context.executor_id,
                "updated_at": now,
                "case_type": case_type,
                "business_key": request.business_key,
                "title": request.title,
                "purpose": context.purpose,
                "owner_id": request.owner_id,
                "status": "AwaitingAssignment",
                "priority": request.priority,
                "deadline_at": request.deadline_at.astimezone(UTC),
                "authority": "PLATFORM_CASE",
                "source_system_id": None,
                "external_case_id": None,
                "business_state": {
                    **state,
                    "source_case_ref": request.source_case_ref,
                },
                "completion_rule_id": request.completion_rule_id
                or uuid5(NAMESPACE_URL, "urn:senly:cases:completion:" + request.mode + ":v1"),
                "rule_version": 1,
                "source_refs": list(request.source_refs),
                "acceptance_ref": None,
                "reopened_from_version": None,
            }
            connection.execute(insert(case_table).values(**row))
            view = _case_view(row, [])
            payload = view.model_dump(mode="json")
            self._insert_revision(
                connection,
                context,
                case_id,
                case_id,
                1,
                {
                    **payload,
                    "revision": {
                        "title": "新建事项",
                        "detail": request.title,
                        "event_type": "createCase",
                    },
                },
                now,
            )
            event_id = uuid4()
            connection.execute(
                insert(self.command).values(
                    **scope,
                    command_id=uuid4(),
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                    case_id=case_id,
                    executor_id=context.executor_id,
                    operation="createCase",
                    idempotency_key=key,
                    parameter_hash=digest,
                    resource_id=case_id,
                    result_version=1,
                    response=payload,
                )
            )
            self.audit.append(
                connection,
                context,
                self._audit_draft(
                    context,
                    case_id,
                    event_id,
                    "createCase",
                    1,
                    now,
                    policy,
                    request.source_refs,
                ),
            )
            self.notifications.enqueue_case(
                connection,
                context,
                case_id,
                1,
                {request.owner_id, context.executor_id},
                event_id,
                "createCase",
                now,
            )
            self._insert_work_items(connection, context, case_id, request.work_items, now, policy)
            return view

    def _insert_work_items(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        case_id: UUID,
        specs: list[CaseWorkItemSpec],
        now: datetime,
        policy: Any,
    ) -> None:
        item_ids: list[UUID] = []
        for index, spec in enumerate(specs):
            self._require_member(connection, spec.owner_id, context, now)
            item_id = uuid4()
            item_ids.append(item_id)
            row = {
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
                "work_item_id": item_id,
                "version": 1,
                "created_at": now,
                "created_by": context.executor_id,
                "updated_at": now,
                "case_id": case_id,
                "owner_id": spec.owner_id,
                "title": spec.title,
                "status": "AwaitingReceipt",
                "required": spec.required,
                "result_ref": None,
                "deadline_at": spec.deadline_at.astimezone(UTC),
                "receipt_ref": None,
            }
            connection.execute(insert(self.reader.tables["work-items"]).values(**row))
            view = _work_item_view(row)
            payload = view.model_dump(mode="json")
            self._insert_revision(
                connection,
                context,
                case_id,
                item_id,
                1,
                {
                    **payload,
                    "revision": {
                        "title": "新建岗位任务",
                        "detail": spec.title,
                        "event_type": "createWorkItem",
                    },
                },
                now,
                resource_kind="work_item",
            )
            event_id = uuid4()
            self.audit.append(
                connection,
                context,
                self._audit_draft(
                    context,
                    item_id,
                    event_id,
                    "createWorkItem",
                    1,
                    now,
                    policy,
                    [],
                    object_kind="work-item",
                ),
            )
            self.notifications.enqueue_case(
                connection,
                context,
                case_id,
                1,
                {spec.owner_id, context.executor_id},
                event_id,
                "createWorkItem",
                now,
                source_ref="urn:senly:cases:work-item:" + str(item_id) + ":version:1",
                source_event_key="createWorkItem:" + str(item_id),
            )
            for predecessor in spec.predecessor_indexes:
                if predecessor < 0 or predecessor >= len(specs) or predecessor == index:
                    raise IdentityFailure(422, "WORK_ITEM_DEPENDENCY_INVALID", "前置任务序号无效")
                connection.execute(
                    insert(self.dependency).values(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        case_id=case_id,
                        work_item_id=item_id,
                        predecessor_id=item_ids[predecessor],
                    )
                )

    def workbench(
        self,
        case_id: UUID,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseWorkbenchView:
        with self.reader.engine.begin() as connection:
            self._set_scope(connection, context)
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                case_id,
                "case.read",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            row = (
                connection.execute(
                    select(self.reader.tables["cases"]).where(
                        self.reader.tables["cases"].c.environment_id == context.environment_id,
                        self.reader.tables["cases"].c.organization_id == context.organization_id,
                        self.reader.tables["cases"].c.case_id == case_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应事项")
            allowed = self._allowed_actions(connection, context, case_id)
            profile = _profile(row["business_state"].get("profile"), row["case_type"])
            items = (
                self._work_items(connection, context, case_id)
                if "work_item.read" in allowed
                else []
            )
            handoffs = (
                self._handoffs(connection, context, case_id)
                if "handoff.read" in allowed
                else []
            )
            notifications = (
                self._notifications(connection, context, case_id)
                if "notification.read" in allowed
                else []
            )
            timeline = self._timeline(connection, context, row)
            return CaseWorkbenchView(
                case=_case_view(row, self._run_ids(connection, case_id, context)),
                mode=profile.mode if profile is not None else None,
                profile=profile.model_dump(mode="json") if profile is not None else None,
                work_items=items,
                handoffs=handoffs,
                notifications=notifications,
                timeline=timeline,
                allowed_actions=allowed,
                can_read_work_items="work_item.read" in allowed,
                can_read_handoffs="handoff.read" in allowed,
            )

    def assign(
        self,
        case_id: UUID,
        request: CaseAssignInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            self._require_member_in_connection(current, request.receiver_id, context, now)
            status = next_status(profile.mode, "assign", current["status"], profile, now=now)
            profile.stage = "assigned"
            return Mutation(
                status=status,
                profile=profile,
                title="事项已分配",
                detail=request.reason,
                event_type="assignCase",
                recipients={request.receiver_id},
                evidence_refs=[],
            )

        return self._execute(
            case_id,
            "assignCase",
            "case.assign",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def accept(
        self,
        case_id: UUID,
        request: AcceptResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if current["owner_id"] != context.executor_id:
                raise IdentityFailure(403, "CASE_OWNER_REQUIRED", "事项需要当前责任人接收")
            status = next_status(profile.mode, "accept", current["status"], profile, now=now)
            profile.stage = "accepted"
            return Mutation(
                status=status,
                profile=profile,
                title="事项已接收",
                detail=request.reason,
                event_type="acceptCase",
                evidence_refs=[reference.root for reference in request.result_refs],
            )

        return self._execute(
            case_id,
            "acceptCase",
            "case.accept",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def return_case(
        self,
        case_id: UUID,
        request: ReturnResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if current["owner_id"] != context.executor_id:
                raise IdentityFailure(403, "CASE_OWNER_REQUIRED", "事项需要当前责任人退回")
            status = next_status(profile.mode, "return", current["status"], profile, now=now)
            profile.stage = "returned"
            return Mutation(
                status=status,
                profile=profile,
                title="事项已退回",
                detail=request.reason,
                event_type="returnCase",
                evidence_refs=[reference.root for reference in request.result_refs],
            )

        return self._execute(
            case_id,
            "returnCase",
            "case.return",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def decide(
        self,
        case_id: UUID,
        request: DecisionInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        if not request.verified:
            raise IdentityFailure(422, "CASE_REVIEW_UNVERIFIED", "处理决定需要核对当前对象与授权")

        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if request.conclusion is not None:
                _assign(profile, "conclusion", request.conclusion)
            if request.selected_plan is not None:
                _assign(profile, "selected_plan", request.selected_plan)
            if request.supplement_request is not None:
                _assign(profile, "supplement_request", request.supplement_request)
            if request.quality_state is not None:
                _assign(profile, "quality_state", request.quality_state)
            if request.decision == "hold":
                _assign(profile, "excluded_reason", request.reason)
            status = next_status(
                profile.mode,
                "decide",
                current["status"],
                profile,
                decision=request.decision,
                now=now,
            )
            profile.stage = status
            acceptance_ref = None
            if request.decision == "confirm":
                decision_ref = uuid4()
                profile.decision = _decision_record(request, decision_ref, now)
                acceptance_ref = decision_ref
            return Mutation(
                status=status,
                profile=profile,
                title="处理决定已记录",
                detail=request.reason,
                event_type="decideCase",
                acceptance_ref=acceptance_ref,
                evidence_refs=request.result_refs,
            )

        return self._execute(
            case_id,
            "decideCase",
            "case.decide",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def dispose(
        self,
        case_id: UUID,
        request: DisposalInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if not isinstance(profile, FinanceProfile):
                raise IdentityFailure(409, "CASE_MODE_UNSUPPORTED", "当前事项不是财务差异")
            expected = {item.object_name for item in profile.disposal_items}
            provided = {item.object_name for item in request.items}
            if expected != provided:
                raise IdentityFailure(422, "FINANCE_DISPOSAL_ITEMS_MISMATCH", "处置核对项不完整")
            if any(not item.verified for item in request.items):
                raise IdentityFailure(422, "FINANCE_DISPOSAL_UNVERIFIED", "处置核对仍有未确认项")
            profile.disposal_items = request.items
            decision_ref = uuid4()
            profile.disposal = FinanceDisposal(
                explanation=request.explanation,
                evidence_refs=request.evidence_refs,
                approval_ref=request.approval_ref,
                decided_at=now,
                decision_ref=decision_ref,
            )
            status = next_status(
                profile.mode, "disposal", current["status"], profile, now=now
            )
            profile.stage = "disposal_confirmed"
            return Mutation(
                status=status,
                profile=profile,
                title="财务差异处置已确认",
                detail=request.reason,
                event_type="disposeFinanceDifference",
                acceptance_ref=decision_ref,
                evidence_refs=request.evidence_refs,
            )

        return self._execute(
            case_id,
            "disposeFinanceDifference",
            "case.dispose",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def record_stage(
        self,
        case_id: UUID,
        request: StageInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if not isinstance(profile, HrProfile):
                raise IdentityFailure(409, "CASE_MODE_UNSUPPORTED", "当前事项不是人事服务")
            if request.process_ref is not None:
                profile.process_ref = request.process_ref
            profile.stages = [
                *profile.stages,
                HrStage(
                    stage=request.stage,
                    owner_id=request.owner_id,
                    result=request.result,
                    at=now,
                    deadline_at=request.deadline_at.astimezone(UTC),
                    evidence_refs=request.evidence_refs,
                ),
            ]
            status = next_status(profile.mode, "stage", current["status"], profile, now=now)
            profile.stage = request.stage
            return Mutation(
                status=status,
                profile=profile,
                title="人事服务进度已更新",
                detail=request.result,
                event_type="recordHrStage",
                evidence_refs=request.evidence_refs,
            )

        return self._execute(
            case_id,
            "recordHrStage",
            "case.stage",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def record_receipt(
        self,
        case_id: UUID,
        request: ReceiptInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if profile.mode in {"hr_service", "legal_material", "finance_discrepancy"}:
                _assign(profile, "receipt_state", "Received")
            if isinstance(profile, LegalProfile):
                profile.receiver_id = context.executor_id
            status = next_status(profile.mode, "receipt", current["status"], profile, now=now)
            profile.stage = "received"
            return Mutation(
                status=status,
                profile=profile,
                title="事项结果已接收",
                detail=request.reason,
                event_type="recordCaseReceipt",
                acceptance_ref=uuid4(),
                evidence_refs=request.result_refs,
            )

        return self._execute(
            case_id,
            "recordCaseReceipt",
            "case.receive",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def countersign(
        self,
        case_id: UUID,
        request: CountersignInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if not isinstance(profile, LegalProfile):
                raise IdentityFailure(409, "CASE_MODE_UNSUPPORTED", "当前事项不是法务行政材料")
            if request.material_version != profile.version:
                raise IdentityFailure(409, "LEGAL_MATERIAL_VERSION_CONFLICT", "会签材料版本不一致")
            if request.role not in profile.required_signers:
                raise IdentityFailure(403, "LEGAL_SIGNER_REQUIRED", "当前岗位不在会签范围")
            signature_ref = uuid4()
            profile.signatures = [
                *profile.signatures,
                LegalSignature(
                    role=request.role,
                    material_version=request.material_version,
                    decision=request.decision,
                    evidence_refs=request.evidence_refs,
                    signed_at=now,
                    signature_ref=signature_ref,
                ),
            ]
            status = next_status(
                profile.mode,
                "countersign",
                current["status"],
                profile,
                decision=request.decision,
                now=now,
            )
            profile.stage = "countersigned" if status == "AwaitingAcceptance" else "countersign"
            if signatures_complete(profile):
                profile.countersign_ref = "urn:senly:cases:countersign:" + str(case_id)
            acceptance_ref = signature_ref if signatures_complete(profile) else None
            return Mutation(
                status=status,
                profile=profile,
                title="会签记录已保存",
                detail=request.reason,
                event_type="recordCountersign",
                acceptance_ref=acceptance_ref,
                evidence_refs=request.evidence_refs,
            )

        return self._execute(
            case_id,
            "recordCountersign",
            "case.countersign",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def save_body(
        self,
        case_id: UUID,
        request: BodyInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            if not isinstance(profile, LegalProfile):
                raise IdentityFailure(409, "CASE_MODE_UNSUPPORTED", "当前事项没有正文")
            profile.body = request.body
            return Mutation(
                status=current["status"],
                profile=profile,
                title="事项正文已保存",
                detail=request.reason,
                event_type="saveCaseBody",
            )

        return self._execute(
            case_id,
            "saveCaseBody",
            "case.update",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def complete(
        self,
        case_id: UUID,
        request: CompleteResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            item_rows = self._work_item_rows(
                current["environment_id"], current["organization_id"], case_id
            )
            required = {row.work_item_id for row in item_rows if row.required}
            completed = {
                row.work_item_id
                for row in item_rows
                if row.required and row.status == "Completed"
            }
            pending = {
                row.handoff_id
                for row in self._handoff_rows(
                    current["environment_id"], current["organization_id"], case_id
                )
                if row.status == "AwaitingReceipt"
            }
            state = _project_state(current["business_state"])
            constraint_version = None
            constraints_satisfied = None
            if isinstance(profile, ResourcePlanProfile):
                constraint_version = profile.constraint_version
                constraints_satisfied = profile.constraints_satisfied
            facts = CompletionFacts(
                environment_id=current["environment_id"],
                organization_id=current["organization_id"],
                case_id=case_id,
                status=current["status"],
                authority=Authority(current["authority"]),
                required_work_items=frozenset(required),
                completed_work_items=frozenset(completed),
                pending_handoffs=frozenset(pending),
                source_business_state=BusinessState.model_validate(state),
                source_terminal=None,
                acceptance_ref=current["acceptance_ref"],
                requires_constraints=profile.mode == "resource_plan",
                constraint_version=constraint_version,
                constraints_satisfied=constraints_satisfied,
                unresolved_result_refs=frozenset(),
            )
            assert_can_complete(context, facts)
            status = next_status(profile.mode, "complete", current["status"], profile, now=now)
            profile.stage = "completed"
            return Mutation(
                status=status,
                profile=profile,
                title="事项已完成",
                detail=request.reason,
                event_type="completeCase",
                acceptance_ref=current["acceptance_ref"],
                evidence_refs=[reference.root for reference in request.result_refs],
            )

        return self._execute(
            case_id,
            "completeCase",
            "case.complete",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
        )

    def reopen(
        self,
        case_id: UUID,
        request: ReopenResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        def mutate(
            current: RowMapping, profile: ProfileModel | None, now: datetime
        ) -> Mutation:
            assert profile is not None
            status = next_status(profile.mode, "reopen", current["status"], profile, now=now)
            profile.stage = "reopened"
            source_ref = "urn:senly:cases:source-event:" + str(request.source_event_id)
            return Mutation(
                status=status,
                profile=profile,
                title="事项已重新开启",
                detail=request.reason,
                event_type="reopenCase",
                evidence_refs=[reference.root for reference in request.result_refs],
                source_ref=source_ref,
                source_event_key="reopenCase",
            )

        return self._execute(
            case_id,
            "reopenCase",
            "case.reopen",
            request,
            key,
            expected_version,
            authenticated,
            context,
            mutate,
            reopened=True,
        )

    def _execute(
        self,
        case_id: UUID,
        operation: str,
        action: str,
        request: BaseModel,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
        mutate: Mutator,
        reopened: bool = False,
    ) -> CaseView:
        if expected_version is None:
            raise IdentityFailure(428, "CASE_VERSION_REQUIRED", "处理需要当前If-Match版本")
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        document = request.model_dump(mode="json")
        digest = parameter_digest(
            {"resource_id": str(case_id), "expected_version": expected_version, "input": document}
        )
        scope = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
        }
        cases = self.reader.tables["cases"]
        with self.reader.engine.begin() as connection:
            self._set_scope(connection, context)
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                case_id,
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
                (cases.c.environment_id == context.environment_id)
                & (cases.c.organization_id == context.organization_id)
                & (cases.c.case_id == case_id)
            )
            current = (
                connection.execute(select(cases).where(condition).with_for_update())
                .mappings()
                .one_or_none()
            )
            if current is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应事项")
            prior = self._prior_command(connection, context, operation, key)
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "原请求对应不同处理内容")
                return _case_view(prior["response"], [])
            if str(current["version"]) != expected_version:
                raise IdentityFailure(409, "CASE_VERSION_CONFLICT", "事项版本已经变化")
            profile = _profile(current["business_state"].get("profile"), current["case_type"])
            if profile is None:
                raise IdentityFailure(409, "CASE_MODE_UNSUPPORTED", "当前事项缺少工作模式档案")
            if current["purpose"] != context.purpose:
                raise IdentityFailure(403, "CASE_PURPOSE_REQUIRED", "事项用途与当前范围不一致")
            now = datetime.now(UTC)
            mutation = mutate(current, profile, now)
            policy = self._policy(context, now)
            version = int(current["version"]) + 1
            state = {
                **current["business_state"],
                "state": mutation.status,
                "version": str(version),
                "profile": mutation.profile.model_dump(mode="json")
                if mutation.profile is not None
                else current["business_state"].get("profile"),
            }
            values = {
                "version": version,
                "updated_at": now,
                "status": mutation.status,
                "business_state": state,
                "acceptance_ref": mutation.acceptance_ref,
            }
            if reopened:
                values["reopened_from_version"] = int(current["version"])
            connection.execute(update(cases).where(condition).values(**values))
            updated = {**dict(current), **values}
            view = _case_view(updated, self._run_ids(connection, case_id, context))
            payload = view.model_dump(mode="json")
            self._insert_revision(
                connection,
                context,
                case_id,
                case_id,
                version,
                {
                    **payload,
                    "revision": {
                        "title": mutation.title,
                        "detail": mutation.detail,
                        "event_type": mutation.event_type,
                    },
                },
                now,
            )
            event_id = uuid4()
            connection.execute(
                insert(self.command).values(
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
                    resource_id=case_id,
                    result_version=version,
                    response=payload,
                )
            )
            evidence = dict.fromkeys(
                [policy.source_ref, *(item for item in mutation.evidence_refs if item)]
            )
            self.audit.append(
                connection,
                context,
                self._audit_draft(
                    context,
                    case_id,
                    event_id,
                    operation,
                    version,
                    now,
                    policy,
                    list(evidence),
                ),
            )
            recipients = {
                current["owner_id"],
                current["created_by"],
                context.executor_id,
                *mutation.recipients,
            }
            self.notifications.enqueue_case(
                connection,
                context,
                case_id,
                version,
                recipients,
                event_id,
                mutation.event_type,
                now,
                source_ref=mutation.source_ref,
                source_event_key=mutation.source_event_key,
            )
            return view

    def _work_item_rows(
        self, environment_id: UUID, organization_id: UUID, case_id: UUID
    ) -> list[RowMapping]:
        table = self.reader.tables["work-items"]
        with self.reader.engine.connect() as connection:
            self._set_scope_values(connection, environment_id, organization_id)
            return list(
                connection.execute(
                    select(table).where(
                        table.c.environment_id == environment_id,
                        table.c.organization_id == organization_id,
                        table.c.case_id == case_id,
                    )
                )
                .mappings()
                .all()
            )

    def _handoff_rows(
        self, environment_id: UUID, organization_id: UUID, case_id: UUID
    ) -> list[RowMapping]:
        table = self.reader.tables["handoffs"]
        with self.reader.engine.connect() as connection:
            self._set_scope_values(connection, environment_id, organization_id)
            return list(
                connection.execute(
                    select(table).where(
                        table.c.environment_id == environment_id,
                        table.c.organization_id == organization_id,
                        table.c.case_id == case_id,
                    )
                )
                .mappings()
                .all()
            )

    def _work_items(
        self, connection: Connection, context: TrustedExecutionContext, case_id: UUID
    ) -> list[WorkItemView]:
        table = self.reader.tables["work-items"]
        rows = connection.execute(
            select(table)
            .where(
                table.c.environment_id == context.environment_id,
                table.c.organization_id == context.organization_id,
                table.c.case_id == case_id,
            )
            .order_by(table.c.created_at, table.c.work_item_id)
        ).mappings()
        return [_work_item_view(row) for row in rows]

    def _handoffs(
        self, connection: Connection, context: TrustedExecutionContext, case_id: UUID
    ) -> list[HandoffView]:
        table = self.reader.tables["handoffs"]
        rows = connection.execute(
            select(table)
            .where(
                table.c.environment_id == context.environment_id,
                table.c.organization_id == context.organization_id,
                table.c.case_id == case_id,
            )
            .order_by(table.c.created_at, table.c.handoff_id)
        ).mappings()
        return [_handoff_view(row) for row in rows]

    def _notifications(
        self, connection: Connection, context: TrustedExecutionContext, case_id: UUID
    ) -> list[NotificationView]:
        rows = (
            connection.execute(
                select(self.outbox)
                .where(
                    self.outbox.c.environment_id == context.environment_id,
                    self.outbox.c.organization_id == context.organization_id,
                    self.outbox.c.case_id == case_id,
                    self.outbox.c.recipient_id == context.executor_id,
                )
                .order_by(self.outbox.c.created_at.desc(), self.outbox.c.notification_id)
            )
            .mappings()
            .all()
        )
        return [self._notification_view(row) for row in rows if row["case_id"] == case_id]

    def _notification_view(self, row: RowMapping) -> NotificationView:
        event_type = "caseEvent"
        with self.reader.engine.connect() as connection:
            self._set_scope_values(
                connection, row["environment_id"], row["organization_id"]
            )
            value = connection.scalar(
                select(self.events.c.event_type).where(
                    self.events.c.environment_id == row["environment_id"],
                    self.events.c.organization_id == row["organization_id"],
                    self.events.c.event_id == row["event_id"],
                )
            )
            if value is not None:
                event_type = str(value)
        return NotificationView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            notification_id=row["notification_id"],
            version=str(row["version"]),
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
            case_id=row["case_id"],
            event_id=row["event_id"],
            event_type=event_type,
            recipient_id=row["recipient_id"],
            purpose=row["purpose"],
            status=row["status"],
            title=EVENT_TITLES.get(event_type, "事项通知") + " · " + DELIVERY_TITLES[row["status"]],
            delivery_ref=row["delivery_ref"],
            receipt_ref=row["receipt_ref"],
        )

    def _timeline(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> list[TimelineEntry]:
        entries: list[TimelineEntry] = [
            TimelineEntry(
                entry_id=row["case_id"],
                at=_utc(row["created_at"]),
                kind="createCase",
                actor_id=row["created_by"],
                title="新建事项",
                detail=row["title"],
                status="AwaitingAssignment",
            )
        ]
        revisions = (
            connection.execute(
                select(self.revision)
                .where(
                    self.revision.c.environment_id == context.environment_id,
                    self.revision.c.organization_id == context.organization_id,
                    self.revision.c.case_id == row["case_id"],
                    self.revision.c.resource_kind == "case",
                )
                .order_by(self.revision.c.version)
            )
            .mappings()
            .all()
        )
        for revision in revisions:
            moment = _utc(revision["recorded_at"])
            if moment <= _utc(row["created_at"]):
                continue
            detail = revision["payload"].get("revision", {})
            entries.append(
                TimelineEntry(
                    entry_id=revision["resource_id"],
                    at=moment,
                    kind=str(detail.get("event_type", "caseChanged")),
                    actor_id=revision["actor_id"],
                    title=str(detail.get("title", "事项已更新")),
                    detail=str(detail.get("detail", "")),
                    status=str(revision["payload"].get("status", row["status"])),
                )
            )
        return entries

    def _allowed_actions(
        self, connection: Connection, context: TrustedExecutionContext, case_id: UUID
    ) -> list[str]:
        values = connection.execute(
            text(
                "SELECT DISTINCT action FROM identity.resource_grant "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND principal_id=:principal AND resource_id IN (:resource,:organization) "
                "AND purpose=:purpose AND valid_from<=:now AND valid_until>:now "
                "AND revoked_at IS NULL ORDER BY action"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "resource": case_id,
                "purpose": context.purpose,
                "now": datetime.now(UTC),
            },
        ).scalars()
        return sorted(set(values))

    def _run_ids(
        self, connection: Connection, case_id: UUID, context: TrustedExecutionContext
    ) -> list[UUID]:
        table = self.reader.runs
        return list(
            connection.execute(
                select(table.c.run_id)
                .where(
                    table.c.environment_id == context.environment_id,
                    table.c.organization_id == context.organization_id,
                    table.c.case_id == case_id,
                )
                .order_by(table.c.created_at, table.c.run_id)
            ).scalars()
        )

    def _insert_revision(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        case_id: UUID,
        resource_id: UUID,
        version: int,
        payload: dict[str, Any],
        now: datetime,
        resource_kind: str = "case",
    ) -> None:
        connection.execute(
            insert(self.revision).values(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                case_id=case_id,
                resource_kind=resource_kind,
                resource_id=resource_id,
                version=version,
                payload=payload,
                actor_id=context.executor_id,
                recorded_at=now,
            )
        )

    def _prior_command(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
    ) -> RowMapping | None:
        return (
            connection.execute(
                select(self.command).where(
                    self.command.c.environment_id == context.environment_id,
                    self.command.c.organization_id == context.organization_id,
                    self.command.c.executor_id == context.executor_id,
                    self.command.c.operation == operation,
                    self.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )

    def _require_member(
        self,
        connection: Connection,
        principal_id: UUID,
        context: TrustedExecutionContext,
        now: datetime,
    ) -> None:
        store = self.reader.store
        owner = connection.execute(
            select(store.principal.c.enabled).where(
                store.principal.c.environment_id == context.environment_id,
                store.principal.c.principal_id == principal_id,
            )
        ).scalar_one_or_none()
        membership = connection.execute(
            select(store.membership.c.principal_id).where(
                store.membership.c.environment_id == context.environment_id,
                store.membership.c.organization_id == context.organization_id,
                store.membership.c.principal_id == principal_id,
                store.membership.c.valid_from <= now,
                (store.membership.c.valid_until.is_(None))
                | (store.membership.c.valid_until > now),
            )
        ).first()
        if owner is not True or membership is None:
            raise IdentityFailure(403, "CASE_MEMBER_UNAVAILABLE", "责任人当前身份或组织无效")

    def _require_member_in_connection(
        self,
        current: RowMapping,
        principal_id: UUID,
        context: TrustedExecutionContext,
        now: datetime,
    ) -> None:
        with self.reader.engine.connect() as connection:
            self._set_scope_values(
                connection, current["environment_id"], current["organization_id"]
            )
            self._require_member(connection, principal_id, context, now)

    def _policy(self, context: TrustedExecutionContext, now: datetime) -> Any:
        policy = self.policies.current(context)
        if (
            policy.environment_id != context.environment_id
            or policy.organization_id != context.organization_id
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _audit_draft(
        self,
        context: TrustedExecutionContext,
        resource_id: UUID,
        event_id: UUID,
        operation: str,
        version: int,
        now: datetime,
        policy: Any,
        evidence: list[str],
        object_kind: str = "case",
    ) -> AuditEventDraft:
        roots = dict.fromkeys([policy.source_ref, *evidence])
        return AuditEventDraft(
            event_id=event_id,
            resource_id=resource_id,
            event_type=operation,
            run_id=None,
            step_id=None,
            trace_id=None,
            span_id=None,
            parent_span_id=None,
            occurred_at=now,
            object_ref="urn:senly:cases:" + object_kind + ":" + str(resource_id),
            object_version=str(version),
            outcome=Outcome.Succeeded,
            evidence_refs=[EvidenceRef(root=root) for root in roots],
            retention_policy_id=policy.retention_policy_id,
            correction_of=None,
            correction_reason=None,
            integrity_state=IntegrityState.Complete,
        )

    def _set_scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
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

    def _set_scope_values(
        self, connection: Connection, environment_id: UUID, organization_id: UUID
    ) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(environment_id), "organization": str(organization_id)},
        )


def install_case_api(
    application: FastAPI,
    workbench: CaseWorkbench,
    completions: WorkItemCompletions,
    center: CaseNotificationCenter,
    authorize: Authorize,
    organization: UUID,
) -> None:
    router = APIRouter()

    @application.exception_handler(ModeError)
    async def mode_failure(request: Request, error: ModeError) -> JSONResponse:
        return JSONResponse(
            {
                "code": error.code,
                "request_id": str(request.state.request_id),
                "message": str(error),
                "recovery_action": "READ_CURRENT",
                "retryable": False,
                "related_refs": [],
            },
            status_code=error.status_code,
        )

    def case_command(
        path: str,
        operation_id: str,
        permission: str,
        handler: Callable[..., CaseView],
    ) -> None:
        def endpoint(
            id: UUID,
            body: dict[str, Any],
            request: Request,
            response: Response,
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session_cookie: Annotated[str | None, Depends(session_cookie)],
            key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
            if_match: Annotated[
                str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
            ] = None,
        ) -> CaseView:
            authenticated, context = authorize(request, id, permission, credentials)
            expected = None if if_match is None else if_match[1:-1]
            view = handler(id, body, key, expected, authenticated, context)
            response.headers["ETag"] = '"' + view.version + '"'
            return view

        router.add_api_route(
            path,
            endpoint,
            methods=["POST"],
            response_model=CaseView,
            operation_id=operation_id,
            openapi_extra={"x-permission": permission},
        )

    @router.post(
        "/api/v1/cases",
        status_code=201,
        response_model=CaseView,
        operation_id="createCase",
        openapi_extra={"x-permission": "case.create"},
    )
    def create(
        body: CaseOpenRequest,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> CaseView:
        authenticated, context = authorize(request, organization, "case.create", credentials)
        view = workbench.create(body, key, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    @router.get(
        "/api/v1/cases/{id}/workbench",
        response_model=CaseWorkbenchView,
        operation_id="getCaseWorkbench",
        openapi_extra={"x-permission": "case.read"},
    )
    def read_workbench(
        id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> CaseWorkbenchView:
        authenticated, context = authorize(request, id, "case.read", credentials)
        return workbench.workbench(id, authenticated, context)

    @router.post(
        "/api/v1/work-items/{id}/complete",
        response_model=WorkItemView,
        operation_id="completeWorkItem",
        openapi_extra={"x-permission": "work_item.complete"},
    )
    def complete_work_item(
        id: UUID,
        body: CompleteResourceInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        if_match: Annotated[
            str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
        ] = None,
    ) -> WorkItemView:
        authenticated, context = authorize(request, id, "work_item.complete", credentials)
        expected = None if if_match is None else if_match[1:-1]
        view = completions.complete(id, body, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    @router.get(
        "/api/v1/case-notifications",
        response_model=NotificationPage,
        operation_id="listCaseNotifications",
        openapi_extra={"x-permission": "notification.read"},
    )
    def list_notifications(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        status: str | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> NotificationPage:
        authenticated, context = authorize(request, organization, "notification.read", credentials)
        return center.list(status, limit, cursor, authenticated, context)

    @router.get(
        "/api/v1/case-notifications/{id}",
        response_model=NotificationView,
        operation_id="getCaseNotification",
        openapi_extra={"x-permission": "notification.read"},
    )
    def get_notification(
        id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> NotificationView:
        authenticated, context = authorize(
            request, organization, "notification.read", credentials
        )
        return center.get(id, authenticated, context)

    @router.post(
        "/api/v1/case-notifications/{id}/read",
        response_model=NotificationView,
        operation_id="readCaseNotification",
        openapi_extra={"x-permission": "notification.read"},
    )
    def read_notification(
        id: UUID,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        if_match: Annotated[
            str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
        ] = None,
    ) -> NotificationView:
        authenticated, context = authorize(
            request, organization, "notification.read", credentials
        )
        expected = None if if_match is None else if_match[1:-1]
        view = center.acknowledge(id, key, expected, authenticated, context)
        response.headers["ETag"] = '"' + view.version + '"'
        return view

    # 命令路由共享同一版本头处理，输入分别按正式模型校验。
    def assign(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.assign(
            id, _validated(CaseAssignInput, body), key, expected, authenticated, context
        )

    def accept(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.accept(
            id, _validated(AcceptResourceInput, body), key, expected, authenticated, context
        )

    def return_case(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.return_case(
            id, _validated(ReturnResourceInput, body), key, expected, authenticated, context
        )

    def decide(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.decide(
            id, _validated(DecisionInput, body), key, expected, authenticated, context
        )

    def dispose(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.dispose(
            id, _validated(DisposalInput, body), key, expected, authenticated, context
        )

    def stage(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.record_stage(
            id, _validated(StageInput, body), key, expected, authenticated, context
        )

    def receipt(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.record_receipt(
            id, _validated(ReceiptInput, body), key, expected, authenticated, context
        )

    def countersign(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.countersign(
            id, _validated(CountersignInput, body), key, expected, authenticated, context
        )

    def body(
        id: UUID,
        value: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.save_body(
            id, _validated(BodyInput, value), key, expected, authenticated, context
        )

    def complete(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.complete(
            id, _validated(CompleteResourceInput, body), key, expected, authenticated, context
        )

    def reopen(
        id: UUID,
        body: Any,
        key: str,
        expected: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> CaseView:
        return workbench.reopen(
            id, _validated(ReopenResourceInput, body), key, expected, authenticated, context
        )

    case_command("/api/v1/cases/{id}/assign", "assignCase", "case.assign", assign)
    case_command("/api/v1/cases/{id}/accept", "acceptCase", "case.accept", accept)
    case_command("/api/v1/cases/{id}/return", "returnCase", "case.return", return_case)
    case_command("/api/v1/cases/{id}/decisions", "decideCase", "case.decide", decide)
    case_command("/api/v1/cases/{id}/disposal", "disposeFinanceDifference", "case.dispose", dispose)
    case_command("/api/v1/cases/{id}/stages", "recordHrStage", "case.stage", stage)
    case_command("/api/v1/cases/{id}/receipts", "recordCaseReceipt", "case.receive", receipt)
    case_command(
        "/api/v1/cases/{id}/countersigns", "recordCountersign", "case.countersign", countersign
    )
    case_command("/api/v1/cases/{id}/body", "saveCaseBody", "case.update", body)
    case_command("/api/v1/cases/{id}/complete", "completeCase", "case.complete", complete)
    case_command("/api/v1/cases/{id}/reopen", "reopenCase", "case.reopen", reopen)
    application.include_router(router)
