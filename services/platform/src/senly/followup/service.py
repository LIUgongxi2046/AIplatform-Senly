from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.followup import store
from senly.followup.models import (
    FOLLOWUP_STATUS_LABELS,
    ConsentRevokeInput,
    FollowupCreateInput,
    FollowupEventView,
    FollowupFactsInput,
    FollowupFailureCode,
    FollowupOutreachInput,
    FollowupPage,
    FollowupResultInput,
    FollowupReviewInput,
    FollowupStatus,
    FollowupSummaryView,
    FollowupView,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

FactOrganizer = Callable[[TrustedExecutionContext, FollowupView, str], dict[str, Any]]
OnFollowupHandoff = Callable[[TrustedExecutionContext, FollowupView, str], str | None]


class FollowupFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class FollowupService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Callable[[UUID], str | None] | None = None,
        fact_organizer: FactOrganizer | None = None,
        on_followup_handoff: OnFollowupHandoff | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.fact_organizer = fact_organizer
        self.on_followup_handoff = on_followup_handoff

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise FollowupFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise FollowupFailure(
                403, FollowupFailureCode.DENIED.value, "当前请求超出授权动作"
            )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: list[str],
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise FollowupFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                command_id=str(store.new_id()),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _name(self, context: TrustedExecutionContext) -> str:
        if self.principal_name is not None:
            name = self.principal_name(context.executor_id)
            if name is not None and name.strip():
                return name
        return str(context.executor_id)

    def _task_row(
        self, connection: Connection, scope: dict[str, str], followup_id: str, *, lock: bool
    ) -> RowMapping:
        stmt = select(store.task).where(
            store.task.c.environment_id == scope["environment"],
            store.task.c.organization_id == scope["organization"],
            store.task.c.followup_id == followup_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = connection.execute(stmt).mappings().one_or_none()
        if row is None:
            raise FollowupFailure(
                404, FollowupFailureCode.UNAVAILABLE.value, "当前范围没有对应随访任务"
            )
        return row

    def _append_event(
        self,
        connection: Connection,
        scope: dict[str, str],
        context: TrustedExecutionContext,
        followup_id: str,
        *,
        kind: str,
        title: str,
        detail: str,
    ) -> None:
        current_max = connection.execute(
            select(func.coalesce(func.max(store.event.c.sequence), 0)).where(
                store.event.c.environment_id == scope["environment"],
                store.event.c.organization_id == scope["organization"],
                store.event.c.followup_id == followup_id,
            )
        ).scalar_one()
        connection.execute(
            store.event.insert().values(
                environment_id=scope["environment"],
                organization_id=scope["organization"],
                event_id=str(store.new_id()),
                followup_id=followup_id,
                sequence=int(current_max) + 1,
                kind=kind,
                title=title,
                detail=detail,
                occurred_at=datetime.now(UTC),
                actor_id=str(context.executor_id),
            )
        )

    def _summary(self, row: RowMapping) -> FollowupSummaryView:
        status = FollowupStatus(str(row["status"]))
        return FollowupSummaryView(
            followup_id=str(row["followup_id"]),
            followup_number=str(row["followup_number"]),
            patient_name=str(row["patient_name"]),
            subject=str(row["subject"]),
            consent_scope=str(row["consent_scope"]),
            consent_active=bool(row["consent_active"]),
            assignee_name=str(row["assignee_name"]),
            status=status.value,
            status_label=FOLLOWUP_STATUS_LABELS[status],
            updated_at=store.utc(row["updated_at"]),
        )

    def _task_view(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> FollowupView:
        event_rows = (
            connection.execute(
                select(store.event)
                .where(
                    store.event.c.environment_id == scope["environment"],
                    store.event.c.organization_id == scope["organization"],
                    store.event.c.followup_id == row["followup_id"],
                )
                .order_by(store.event.c.sequence)
            )
            .mappings()
            .all()
        )
        events = [
            FollowupEventView(
                event_id=str(item["event_id"]),
                sequence=int(item["sequence"]),
                kind=str(item["kind"]),
                title=str(item["title"]),
                detail=str(item["detail"]),
                occurred_at=store.utc(item["occurred_at"]),
                actor_id=str(item["actor_id"]),
            )
            for item in event_rows
        ]
        status = FollowupStatus(str(row["status"]))
        return FollowupView(
            followup_id=str(row["followup_id"]),
            followup_number=str(row["followup_number"]),
            patient_name=str(row["patient_name"]),
            subject=str(row["subject"]),
            purpose=str(row["purpose"]),
            consent_scope=str(row["consent_scope"]),
            consent_active=bool(row["consent_active"]),
            assignee_id=str(row["assignee_id"]),
            assignee_name=str(row["assignee_name"]),
            source_doc_ref=str(row["source_doc_ref"]),
            facts_summary=str(row["facts_summary"]),
            pending_checks=[str(item) for item in row["pending_checks"]],
            model_run_id=row["model_run_id"],
            model_call_id=row["model_call_id"],
            draft_version=int(row["draft_version"]),
            channel=row["channel"],
            review_decision=row["review_decision"],
            review_basis=row["review_basis"],
            reviewed_by=row["reviewed_by"],
            reviewed_at=(
                store.utc(row["reviewed_at"]) if row["reviewed_at"] is not None else None
            ),
            approved_draft_version=(
                int(row["approved_draft_version"])
                if row["approved_draft_version"] is not None
                else None
            ),
            outreach_request_id=row["outreach_request_id"],
            channel_receipt_state=row["channel_receipt_state"],
            service_outcome=row["service_outcome"],
            case_id=row["case_id"],
            status=status.value,
            status_label=FOLLOWUP_STATUS_LABELS[status],
            events=events,
            version=int(row["version"]),
            created_at=store.utc(row["created_at"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def list_tasks(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> FollowupPage:
        self._require_action(context, "followup.task.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            stmt = select(store.task).where(
                store.task.c.environment_id == scope["environment"],
                store.task.c.organization_id == scope["organization"],
            )
            if status:
                stmt = stmt.where(store.task.c.status == status)
            if query:
                pattern = f"%{query}%"
                stmt = stmt.where(
                    store.task.c.followup_number.ilike(pattern)
                    | store.task.c.patient_name.ilike(pattern)
                    | store.task.c.subject.ilike(pattern)
                )
            total = len(connection.execute(stmt).mappings().all())
            rows = (
                connection.execute(
                    stmt.order_by(store.task.c.followup_number).offset(offset).limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._summary(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return FollowupPage(items=items, next_cursor=next_cursor, total=total)

    def get_task(self, context: TrustedExecutionContext, followup_id: str) -> FollowupView:
        self._require_action(context, "followup.task.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=False)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止读取健康资料与随访明细",
                )
            return self._task_view(connection, scope, row)

    def create_task(
        self, context: TrustedExecutionContext, body: FollowupCreateInput, key: str
    ) -> FollowupView:
        self._require_action(context, "followup.task.write")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_task", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            followup_id = str(store.new_id())
            count = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.task)
                    .where(
                        store.task.c.environment_id == scope["environment"],
                        store.task.c.organization_id == scope["organization"],
                    )
                ).scalar_one()
            )
            followup_number = f"FU-{now:%y%m}-{count + 1:04d}"
            connection.execute(
                store.task.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    followup_id=followup_id,
                    followup_number=followup_number,
                    patient_name=body.patient_name,
                    subject=body.subject,
                    purpose=body.purpose,
                    consent_scope=body.consent_scope,
                    consent_active=True,
                    assignee_id=str(context.executor_id),
                    assignee_name=self._name(context),
                    source_doc_ref=body.source_doc_ref,
                    facts_summary=body.facts_summary,
                    pending_checks=body.pending_checks,
                    draft_version=1,
                    status=FollowupStatus.PENDING_REVIEW.value,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.created",
                title="创建慢病随访任务",
                detail=f"随访任务 {followup_number} 已建立，等待专业人员整理与复核。",
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.task.created",
                object_ref=f"followup.task:{followup_id}",
                object_version=1,
                evidence=[followup_number, body.consent_scope],
            )
            view = self._task_view(
                connection, scope, self._task_row(connection, scope, followup_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="create_task",
                key=key,
                digest=digest,
                resource_id=followup_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def save_facts(
        self,
        context: TrustedExecutionContext,
        followup_id: str,
        body: FollowupFactsInput,
        key: str,
    ) -> FollowupView:
        self._require_action(context, "followup.task.write")
        digest = parameter_digest({"followup_id": followup_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=True)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止整理或修改随访事实",
                )
            replay = self._replay(connection, context, "save_facts", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            current_view = self._task_view(connection, scope, row)

        facts_summary = body.facts_summary
        pending_checks = list(body.pending_checks)
        model_run_id: str | None = None
        model_call_id: str | None = None
        if body.use_model:
            if self.fact_organizer is None:
                raise FollowupFailure(
                    503,
                    FollowupFailureCode.MODEL_UNAVAILABLE.value,
                    "真实大模型通道未就绪，无法整理随访事实",
                )
            organized = self.fact_organizer(context, current_view, body.facts_summary)
            facts_summary = str(organized["facts_summary"])
            model_run_id = str(UUID(str(organized["model_run_id"])))
            model_call_id = str(UUID(str(organized["model_call_id"])))
            if isinstance(organized.get("pending_checks"), list):
                pending_checks = [str(item) for item in organized["pending_checks"]]

        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=True)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止整理或修改随访事实",
                )
            replay = self._replay(connection, context, "save_facts", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            if int(row["version"]) != current_view.version:
                raise FollowupFailure(
                    409, FollowupFailureCode.CONFLICT.value, "随访资料已更新，请读取当前版本"
                )
            draft_version = int(row["draft_version"]) + 1
            version = int(row["version"]) + 1
            connection.execute(
                store.task.update()
                .where(
                    store.task.c.environment_id == scope["environment"],
                    store.task.c.organization_id == scope["organization"],
                    store.task.c.followup_id == followup_id,
                )
                .values(
                    facts_summary=facts_summary,
                    pending_checks=pending_checks,
                    model_run_id=model_run_id,
                    model_call_id=model_call_id,
                    draft_version=draft_version,
                    review_decision=None,
                    approved_draft_version=None,
                    status=FollowupStatus.PENDING_REVIEW.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.facts_saved",
                title="保存随访事实整理草稿",
                detail=f"随访草稿已更新至 v{draft_version}，进入待专业复核状态。",
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.facts.saved",
                object_ref=f"followup.task:{followup_id}",
                object_version=version,
                evidence=[f"draft_v{draft_version}"],
            )
            view = self._task_view(
                connection, scope, self._task_row(connection, scope, followup_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="save_facts",
                key=key,
                digest=digest,
                resource_id=followup_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def review_task(
        self,
        context: TrustedExecutionContext,
        followup_id: str,
        body: FollowupReviewInput,
        key: str,
    ) -> FollowupView:
        self._require_action(context, "followup.task.review")
        if body.decision == "通过" and not body.verified:
            raise FollowupFailure(
                422,
                FollowupFailureCode.INVALID.value,
                "复核通过前必须勾选已核对当前对象、资料版本与授权范围",
            )
        digest = parameter_digest({"followup_id": followup_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        view: FollowupView | None = None
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=True)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止进行专业复核或放行触达",
                )
            replay = self._replay(connection, context, "review_task", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            version = int(row["version"]) + 1
            if body.decision == "通过":
                next_status = FollowupStatus.PENDING_CONTACT
                approved_ver: int | None = int(row["draft_version"])
                outcome = Outcome.Succeeded
            else:
                next_status = FollowupStatus.PENDING_REVIEW
                approved_ver = None
                outcome = Outcome.Rejected
            connection.execute(
                store.task.update()
                .where(
                    store.task.c.environment_id == scope["environment"],
                    store.task.c.organization_id == scope["organization"],
                    store.task.c.followup_id == followup_id,
                )
                .values(
                    channel=body.channel,
                    review_decision=body.decision,
                    review_basis=body.basis,
                    reviewed_by=self._name(context),
                    reviewed_at=now,
                    approved_draft_version=approved_ver,
                    status=next_status.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.reviewed",
                title=f"专业复核：{body.decision}",
                detail=f"渠道：{body.channel}；依据：{body.basis}",
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.task.reviewed",
                object_ref=f"followup.task:{followup_id}",
                object_version=version,
                evidence=[body.channel, body.decision, body.basis],
                outcome=outcome,
            )
            view = self._task_view(
                connection, scope, self._task_row(connection, scope, followup_id, lock=False)
            )

        if (
            self.on_followup_handoff is not None
            and view is not None
            and body.decision in {"补充材料", "退回"}
        ):
            case_id = self.on_followup_handoff(
                context, view, f"随访复核{body.decision}：{body.basis}"
            )
            if case_id:
                with self.engine.begin() as connection:
                    scope = self._scope(connection, context)
                    connection.execute(
                        store.task.update()
                        .where(
                            store.task.c.environment_id == scope["environment"],
                            store.task.c.organization_id == scope["organization"],
                            store.task.c.followup_id == followup_id,
                        )
                        .values(case_id=case_id, updated_at=datetime.now(UTC))
                    )
                    view = self._task_view(
                        connection,
                        scope,
                        self._task_row(connection, scope, followup_id, lock=False),
                    )

        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay_again = self._replay(connection, context, "review_task", key, digest)
            if replay_again is None and view is not None:
                self._remember(
                    connection,
                    context,
                    operation="review_task",
                    key=key,
                    digest=digest,
                    resource_id=followup_id,
                    version=view.version,
                    response=view.model_dump(mode="json"),
                )
        assert view is not None
        return view

    def send_outreach(
        self,
        context: TrustedExecutionContext,
        followup_id: str,
        body: FollowupOutreachInput,
        key: str,
    ) -> FollowupView:
        self._require_action(context, "followup.task.outreach")
        digest = parameter_digest({"followup_id": followup_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=True)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止提交服务渠道触达",
                )
            replay = self._replay(connection, context, "send_outreach", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            if (
                str(row["status"]) != FollowupStatus.PENDING_CONTACT.value
                or row["review_decision"] != "通过"
                or row["approved_draft_version"] != row["draft_version"]
            ):
                raise FollowupFailure(
                    409,
                    FollowupFailureCode.REVIEW_REQUIRED.value,
                    "未经专业复核通过或草稿已修改，禁止触达会员",
                )
            req_id = f"FU-CRM-{now:%y%m%d}-{int(now.timestamp()) % 100000:05d}"
            version = int(row["version"]) + 1
            connection.execute(
                store.task.update()
                .where(
                    store.task.c.environment_id == scope["environment"],
                    store.task.c.organization_id == scope["organization"],
                    store.task.c.followup_id == followup_id,
                )
                .values(
                    outreach_request_id=req_id,
                    channel_receipt_state="Unknown",
                    status=FollowupStatus.CONTACTED_PENDING_RESULT.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.outreach_sent",
                title="已提交服务渠道触达",
                detail=f"请求编号 {req_id}（{row['channel']}），等待专业人员确认最终服务结果。",
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.outreach.sent",
                object_ref=f"followup.task:{followup_id}",
                object_version=version,
                evidence=[req_id, body.note],
            )
            view = self._task_view(
                connection, scope, self._task_row(connection, scope, followup_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="send_outreach",
                key=key,
                digest=digest,
                resource_id=followup_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def record_result(
        self,
        context: TrustedExecutionContext,
        followup_id: str,
        body: FollowupResultInput,
        key: str,
    ) -> FollowupView:
        self._require_action(context, "followup.task.review")
        digest = parameter_digest({"followup_id": followup_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        view: FollowupView | None = None
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._task_row(connection, scope, followup_id, lock=True)
            if not bool(row["consent_active"]):
                raise FollowupFailure(
                    403,
                    FollowupFailureCode.CONSENT_REVOKED.value,
                    "会员随访授权已撤销，禁止记录完成服务",
                )
            replay = self._replay(connection, context, "record_result", key, digest)
            if replay is not None:
                return FollowupView.model_validate(replay)
            if str(row["status"]) != FollowupStatus.CONTACTED_PENDING_RESULT.value:
                raise FollowupFailure(
                    409,
                    FollowupFailureCode.CONFLICT.value,
                    "请先提交已复核通过的渠道触达后再确认服务结果",
                )
            next_status = {
                "Connected": FollowupStatus.COMPLETED,
                "Unreachable": FollowupStatus.UNREACHABLE_RESCHEDULE,
                "Stopped": FollowupStatus.STOPPED,
            }[body.outcome]
            version = int(row["version"]) + 1
            connection.execute(
                store.task.update()
                .where(
                    store.task.c.environment_id == scope["environment"],
                    store.task.c.organization_id == scope["organization"],
                    store.task.c.followup_id == followup_id,
                )
                .values(
                    channel_receipt_state="Received",
                    service_outcome=body.outcome,
                    status=next_status.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.result_recorded",
                title=f"确认随访结果：{FOLLOWUP_STATUS_LABELS[next_status]}",
                detail=body.detail,
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.result.recorded",
                object_ref=f"followup.task:{followup_id}",
                object_version=version,
                evidence=[body.outcome, body.detail],
            )
            view = self._task_view(
                connection, scope, self._task_row(connection, scope, followup_id, lock=False)
            )

        if (
            self.on_followup_handoff is not None
            and view is not None
            and body.outcome == "Unreachable"
        ):
            case_id = self.on_followup_handoff(
                context, view, f"随访未接通待预约：{body.detail}"
            )
            if case_id:
                with self.engine.begin() as connection:
                    scope = self._scope(connection, context)
                    connection.execute(
                        store.task.update()
                        .where(
                            store.task.c.environment_id == scope["environment"],
                            store.task.c.organization_id == scope["organization"],
                            store.task.c.followup_id == followup_id,
                        )
                        .values(case_id=case_id, updated_at=datetime.now(UTC))
                    )
                    view = self._task_view(
                        connection,
                        scope,
                        self._task_row(connection, scope, followup_id, lock=False),
                    )

        with self.engine.begin() as connection:
            self._scope(connection, context)
            replay_again = self._replay(connection, context, "record_result", key, digest)
            if replay_again is None and view is not None:
                self._remember(
                    connection,
                    context,
                    operation="record_result",
                    key=key,
                    digest=digest,
                    resource_id=followup_id,
                    version=view.version,
                    response=view.model_dump(mode="json"),
                )
        assert view is not None
        return view

    def revoke_consent(
        self,
        context: TrustedExecutionContext,
        followup_id: str,
        body: ConsentRevokeInput,
        key: str,
    ) -> FollowupSummaryView:
        self._require_action(context, "followup.consent.write")
        digest = parameter_digest({"followup_id": followup_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "revoke_consent", key, digest)
            if replay is not None:
                return FollowupSummaryView.model_validate(replay)
            row = self._task_row(connection, scope, followup_id, lock=True)
            version = int(row["version"]) + 1
            connection.execute(
                store.task.update()
                .where(
                    store.task.c.environment_id == scope["environment"],
                    store.task.c.organization_id == scope["organization"],
                    store.task.c.followup_id == followup_id,
                )
                .values(
                    consent_active=False,
                    status=FollowupStatus.CONSENT_REVOKED.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                followup_id,
                kind="followup.consent_revoked",
                title="撤销随访服务授权",
                detail=body.reason,
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(followup_id),
                event_type="followup.consent.revoked",
                object_ref=f"followup.task:{followup_id}",
                object_version=version,
                evidence=[body.reason],
            )
            summary = self._summary(
                self._task_row(connection, scope, followup_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="revoke_consent",
                key=key,
                digest=digest,
                resource_id=followup_id,
                version=version,
                response=summary.model_dump(mode="json"),
            )
            return summary


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment_id,true),"
                "set_config('senly.organization_id',:organization_id,true)"
            ),
            scope,
        )
        existing = int(
            connection.execute(
                select(func.count())
                .select_from(store.task)
                .where(
                    store.task.c.environment_id == environment,
                    store.task.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if existing > 0:
            return
        tasks = [
            (
                "FU-1107-0048",
                "张阿姨",
                "高血压慢病季度用药随访",
                "高血压慢病随访服务",
                "高血压慢病随访（电话/企微，有效期至 2027-11-01）",
                "随访病历摘要-20261107.pdf 第 1 页",
                "近 30 天按医嘱规律服用氨氯地平片 5mg qd，最近一次门店测量血压 128/82 mmHg。",
                ["核对近期是否有头晕或下肢水肿不良反应"],
                FollowupStatus.PENDING_REVIEW.value,
            ),
            (
                "FU-1107-0047",
                "李先生",
                "2型糖尿病血糖监测随访",
                "糖尿病慢病随访服务",
                "糖尿病慢病随访（电话，有效期至 2027-10-15）",
                "糖化血红蛋白复查单-20261105.pdf 第 1 页",
                "空腹血糖波动于 6.8-7.4 mmol/L，建议药师复核二甲双胍餐后服药依从性。",
                ["确认近两周低血糖发生情况"],
                FollowupStatus.PENDING_REVIEW.value,
            ),
            (
                "FU-1106-0042",
                "陈女士",
                "哮喘吸入剂规范使用回访",
                "呼吸慢病药学服务",
                "呼吸慢病随访（企业微信，有效期至 2027-09-30）",
                "药学服务记录-20261106.pdf 第 2 页",
                "已完成吸入装置操作复训，需要确认夜间喘息频率是否改善。",
                [],
                FollowupStatus.PENDING_REVIEW.value,
            ),
        ]
        for (
            number,
            patient,
            subject,
            purpose,
            consent_scope,
            doc_ref,
            summary,
            checks,
            status,
        ) in tasks:
            followup_id = str(store.new_id())
            connection.execute(
                store.task.insert().values(
                    **scope,
                    followup_id=followup_id,
                    followup_number=number,
                    patient_name=patient,
                    subject=subject,
                    purpose=purpose,
                    consent_scope=consent_scope,
                    consent_active=True,
                    assignee_id=str(actor_id),
                    assignee_name="SIMULATED随访药师",
                    source_doc_ref=doc_ref,
                    facts_summary=summary,
                    pending_checks=checks,
                    draft_version=1,
                    status=status,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
            connection.execute(
                store.event.insert().values(
                    **scope,
                    event_id=str(store.new_id()),
                    followup_id=followup_id,
                    sequence=1,
                    kind="followup.created",
                    title="创建慢病随访任务",
                    detail=f"随访任务 {number} 已由授权范围建立。",
                    occurred_at=now,
                    actor_id=str(actor_id),
                )
            )
