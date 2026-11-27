from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.opportunities.service import ReadinessSnapshot
from senly.readiness import store
from senly.readiness.models import (
    CHECK_KIND_LABELS,
    DECISION_LABELS,
    USE_CASE_STATUS_LABELS,
    DiagnosticFinding,
    FiveElements,
    PlanningApproveInput,
    PlanningExitInput,
    PlanningReviewInput,
    ReadinessCheckInput,
    ReadinessCheckKind,
    ReadinessCheckResult,
    ReadinessCheckStatus,
    ReadinessCreateInput,
    ReadinessDecision,
    ReadinessPage,
    ReadinessPatchInput,
    ReadinessView,
    ResourceDecisionInput,
    ResourceDecisionPage,
    ResourceDecisionView,
    UseCaseCreateInput,
    UseCaseDefinition,
    UseCaseDiagnosis,
    UseCasePage,
    UseCasePatchInput,
    UseCaseStatus,
    UseCaseView,
)


type PrincipalName = Callable[[UUID], str | None]


class ReadinessFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ReadinessService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: PrincipalName | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name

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
            raise ReadinessFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise ReadinessFailure(403, "READINESS_SCOPE_DENIED", "当前请求超出授权动作")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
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
            raise ReadinessFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: UUID,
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
                resource_id=str(resource_id),
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    @staticmethod
    def _uuid(value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))

    @staticmethod
    def _time(value: Any) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError("时间字段类型无效")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        return str(principal_id)

    def _normalize_checks(
        self,
        inputs: Sequence[ReadinessCheckInput],
        *,
        now: datetime,
    ) -> list[dict[str, Any]]:
        by_kind: dict[ReadinessCheckKind, ReadinessCheckInput] = {}
        for item in inputs:
            if item.kind in by_kind:
                raise ReadinessFailure(
                    422, "READINESS_CHECK_DUPLICATE", f"就绪检查项重复：{item.kind.value}"
                )
            by_kind[item.kind] = item

        normalized: list[dict[str, Any]] = []
        for kind in ReadinessCheckKind:
            entry = by_kind.get(kind)
            if entry is None:
                normalized.append(
                    ReadinessCheckResult(
                        kind=kind,
                        kind_label=CHECK_KIND_LABELS[kind],
                        status=ReadinessCheckStatus.MISSING,
                        evidence_refs=[],
                        owner_id=None,
                        checked_at=None,
                        expires_at=None,
                        reason=f"尚未登记{CHECK_KIND_LABELS[kind]}证据",
                    ).model_dump(mode="json")
                )
                continue
            evidence_refs = list(dict.fromkeys(ref.strip() for ref in entry.evidence_refs if ref.strip()))
            expired = entry.expires_at is not None and entry.expires_at <= now
            if entry.status is not None:
                status = entry.status
            elif expired:
                status = ReadinessCheckStatus.STALE
            elif evidence_refs and entry.owner_id is not None:
                status = ReadinessCheckStatus.SATISFIED
            elif evidence_refs or entry.owner_id is not None:
                status = ReadinessCheckStatus.VERIFYING
            else:
                status = ReadinessCheckStatus.MISSING
            if status == ReadinessCheckStatus.SATISFIED and (not evidence_refs or entry.owner_id is None):
                status = ReadinessCheckStatus.MISSING
            default_reason = (
                f"{CHECK_KIND_LABELS[kind]}已完成核验"
                if status == ReadinessCheckStatus.SATISFIED
                else (
                    f"{CHECK_KIND_LABELS[kind]}证据已过期，需要重新核验"
                    if status == ReadinessCheckStatus.STALE
                    else f"{CHECK_KIND_LABELS[kind]}缺少有效证据或责任人"
                )
            )
            normalized.append(
                ReadinessCheckResult(
                    kind=kind,
                    kind_label=CHECK_KIND_LABELS[kind],
                    status=status,
                    evidence_refs=evidence_refs,
                    owner_id=entry.owner_id,
                    checked_at=now if status == ReadinessCheckStatus.SATISFIED else None,
                    expires_at=entry.expires_at,
                    reason=(entry.reason.strip() if entry.reason and entry.reason.strip() else default_reason),
                ).model_dump(mode="json")
            )
        return normalized

    def _missing_conditions(
        self,
        use_case_def: UseCaseDefinition | None,
        checks: Sequence[ReadinessCheckResult],
        *,
        valid_until: datetime | None,
        now: datetime,
    ) -> list[str]:
        missing: list[str] = []
        if use_case_def is not None:
            fe = use_case_def.five_elements
            if not (fe.user_type and fe.user_type.strip()):
                missing.append("缺少任务五项要素：User Type")
            if not (fe.interface and fe.interface.strip()):
                missing.append("缺少任务五项要素：Interface")
            if not (fe.decision and fe.decision.strip()):
                missing.append("缺少任务五项要素：Decision")
            if not fe.decision_inputs:
                missing.append("缺少任务五项要素：Decision Inputs")
            if not (fe.action and fe.action.strip()):
                missing.append("缺少任务五项要素：Action 业务动作")
            if use_case_def.final_receiver_id is None:
                missing.append("缺少业务最终接收人")
            if use_case_def.acceptance_scope_ref is None:
                missing.append("缺少独立验收集合与阈值范围引用")
            if use_case_def.responsibility_ref is None:
                missing.append("缺少责任分工记录")
            if use_case_def.resource_plan_ref is None:
                missing.append("缺少资源投入计划")
            if use_case_def.diagnosis is None:
                missing.append("缺少三维诊断结论")
            else:
                for label, finding in (
                    ("人员能力", use_case_def.diagnosis.personnel),
                    ("组织协作", use_case_def.diagnosis.collaboration),
                    ("技术支持", use_case_def.diagnosis.technology),
                ):
                    if finding.state != "Known" or not finding.evidence_refs:
                        missing.append(f"三维诊断（{label}）尚为 Unknown 或缺少真实证据")
        for check in checks:
            if check.status != ReadinessCheckStatus.SATISFIED:
                missing.append(f"{check.kind_label}：{check.reason}")
            elif check.expires_at is not None and check.expires_at <= now:
                missing.append(f"{check.kind_label}：证据已过期")
        if valid_until is not None and valid_until <= now:
            missing.append("当前准入结论已超过有效期")
        return missing

    def _use_case_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        use_case_id: UUID,
        *,
        for_update: bool,
    ) -> RowMapping:
        statement = select(store.use_case).where(
            store.use_case.c.environment_id == scope["environment"],
            store.use_case.c.organization_id == scope["organization"],
            store.use_case.c.use_case_id == str(use_case_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise ReadinessFailure(404, "USE_CASE_NOT_FOUND", "当前范围没有对应用例记录")
        return row

    def _readiness_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        readiness_id: UUID,
        *,
        for_update: bool,
    ) -> RowMapping:
        statement = select(store.readiness_record).where(
            store.readiness_record.c.environment_id == scope["environment"],
            store.readiness_record.c.organization_id == scope["organization"],
            store.readiness_record.c.readiness_id == str(readiness_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise ReadinessFailure(404, "READINESS_NOT_FOUND", "当前范围没有对应就绪记录")
        return row

    def _use_case_view(self, row: RowMapping) -> UseCaseView:
        status = UseCaseStatus(str(row["status"]))
        owner_id = self._uuid(row["owner_id"])
        return UseCaseView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            use_case_id=self._uuid(row["use_case_id"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            opportunity_id=self._uuid(row["opportunity_id"]),
            scene_code=None if row["scene_code"] is None else str(row["scene_code"]),
            title=str(row["title"]),
            owner_id=owner_id,
            owner_name=self._name_for(owner_id),
            scope_ref=self._uuid(row["scope_ref"]),
            status=status.value,
            status_label=USE_CASE_STATUS_LABELS[status],
            definition=UseCaseDefinition.model_validate(row["definition"]),
            readiness_ref=(
                None if row["readiness_ref"] is None else self._uuid(row["readiness_ref"])
            ),
            decision_ref=(
                None if row["decision_ref"] is None else self._uuid(row["decision_ref"])
            ),
            exit_request_ref=(
                None if row["exit_request_ref"] is None else self._uuid(row["exit_request_ref"])
            ),
        )

    def _readiness_view(
        self, row: RowMapping, use_case_row: RowMapping | None
    ) -> ReadinessView:
        now = datetime.now(UTC)
        decision = ReadinessDecision(str(row["decision"]))
        owner_id = self._uuid(row["owner_id"])
        checks = [ReadinessCheckResult.model_validate(item) for item in row["checks"]]
        use_case_def = (
            None
            if use_case_row is None
            else UseCaseDefinition.model_validate(use_case_row["definition"])
        )
        valid_until = None if row["valid_until"] is None else self._time(row["valid_until"])
        missing = self._missing_conditions(use_case_def, checks, valid_until=valid_until, now=now)
        return ReadinessView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            readiness_id=self._uuid(row["readiness_id"]),
            version=str(row["version"]),
            created_at=self._time(row["created_at"]),
            created_by=self._uuid(row["created_by"]),
            updated_at=self._time(row["updated_at"]),
            use_case_id=self._uuid(row["use_case_id"]),
            revision=str(row["revision"]),
            owner_id=owner_id,
            owner_name=self._name_for(owner_id),
            scope_ref=self._uuid(row["scope_ref"]),
            evidence_ref=self._uuid(row["evidence_ref"]),
            checks=checks,
            decision=decision,
            decision_label=DECISION_LABELS[decision],
            decision_ref=(
                None if row["decision_ref"] is None else self._uuid(row["decision_ref"])
            ),
            effective=bool(row["effective"]) and not missing and use_case_row is not None,
            valid_until=valid_until,
            scope_version_label=(
                None if row["scope_version_label"] is None else str(row["scope_version_label"])
            ),
            reason=None if row["reason"] is None else str(row["reason"]),
            missing_conditions=missing,
            exit_request_ref=(
                None if row["exit_request_ref"] is None else self._uuid(row["exit_request_ref"])
            ),
        )

    def list_use_cases(
        self,
        context: TrustedExecutionContext,
        *,
        opportunity_id: UUID | None = None,
        owner_id: UUID | None = None,
        status: str | None = None,
        scene_code: str | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> UseCasePage:
        self._require_action(context, "use_case.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.use_case).where(
                store.use_case.c.environment_id == scope["environment"],
                store.use_case.c.organization_id == scope["organization"],
            )
            if opportunity_id is not None:
                statement = statement.where(store.use_case.c.opportunity_id == str(opportunity_id))
            if owner_id is not None:
                statement = statement.where(store.use_case.c.owner_id == str(owner_id))
            if status is not None:
                statement = statement.where(store.use_case.c.status == status)
            if scene_code is not None:
                statement = statement.where(store.use_case.c.scene_code == scene_code)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.use_case.c.title.ilike(pattern)
                    | store.use_case.c.scene_code.ilike(pattern)
                )
            total = len(connection.execute(statement).all())
            rows = (
                connection.execute(
                    statement.order_by(store.use_case.c.updated_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._use_case_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return UseCasePage(
                items=items, next_cursor=next_cursor, total=total, as_of=datetime.now(UTC)
            )

    def get_use_case(self, context: TrustedExecutionContext, use_case_id: UUID) -> UseCaseView:
        self._require_action(context, "use_case.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )

    def create_use_case(
        self, context: TrustedExecutionContext, body: UseCaseCreateInput, key: str
    ) -> UseCaseView:
        self._require_action(context, "use_case.create")
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        use_case_id = store.new_id()
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "createUseCase", key, digest)
            if replay is not None:
                return UseCaseView.model_validate(replay)
            connection.execute(
                store.use_case.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    use_case_id=str(use_case_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    opportunity_id=str(body.opportunity_id),
                    scene_code=body.scene_code,
                    title=body.title,
                    owner_id=str(body.owner_id),
                    scope_ref=str(body.scope_ref),
                    status=UseCaseStatus.PENDING_DIAGNOSIS.value,
                    definition=body.definition.model_dump(mode="json"),
                    readiness_ref=None,
                    decision_ref=None,
                    exit_request_ref=None,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=use_case_id,
                event_type="use_case_created",
                object_ref=f"readiness.use_case/{use_case_id}",
                object_version=1,
                evidence=[
                    str(body.opportunity_id),
                    body.definition.evidence_ref or str(use_case_id),
                ],
            )
            view = self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="createUseCase",
                key=key,
                digest=digest,
                resource_id=use_case_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def patch_use_case(
        self,
        context: TrustedExecutionContext,
        use_case_id: UUID,
        body: UseCasePatchInput,
        expected_version: str | None,
        key: str,
    ) -> UseCaseView:
        self._require_action(context, "use_case.update")
        digest = parameter_digest({"use_case_id": str(use_case_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "patchUseCase", key, digest)
            if replay is not None:
                return UseCaseView.model_validate(replay)
            row = self._use_case_row(connection, scope, use_case_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "用例版本已更新，请重新读取")
            if row["status"] == UseCaseStatus.EXITED.value:
                raise ReadinessFailure(409, "USE_CASE_EXITED", "已退出用例不可修改范围")
            next_version = int(row["version"]) + 1
            scope_changed = (
                (body.scope_ref is not None and str(body.scope_ref) != str(row["scope_ref"]))
                or body.definition is not None
            )
            updates: dict[str, Any] = {"version": next_version, "updated_at": now}
            if body.scene_code is not None:
                updates["scene_code"] = body.scene_code
            if body.title is not None:
                updates["title"] = body.title
            if body.owner_id is not None:
                updates["owner_id"] = str(body.owner_id)
            if body.scope_ref is not None:
                updates["scope_ref"] = str(body.scope_ref)
            if body.definition is not None:
                updates["definition"] = body.definition.model_dump(mode="json")
            if scope_changed:
                effective_rows = (
                    connection.execute(
                        select(store.readiness_record)
                        .where(
                            store.readiness_record.c.environment_id == scope["environment"],
                            store.readiness_record.c.organization_id == scope["organization"],
                            store.readiness_record.c.use_case_id == str(use_case_id),
                            store.readiness_record.c.effective.is_(True),
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .all()
                )
                for eff in effective_rows:
                    stale_checks: list[dict[str, Any]] = []
                    for chk in eff["checks"]:
                        copied = dict(chk)
                        if copied.get("status") == ReadinessCheckStatus.SATISFIED.value:
                            copied["status"] = ReadinessCheckStatus.STALE.value
                            copied["reason"] = "用例范围或关键条件已变更，原证据待复审"
                        stale_checks.append(copied)
                    connection.execute(
                        store.readiness_record.update()
                        .where(
                            store.readiness_record.c.environment_id == scope["environment"],
                            store.readiness_record.c.organization_id == scope["organization"],
                            store.readiness_record.c.readiness_id == str(eff["readiness_id"]),
                        )
                        .values(
                            version=int(eff["version"]) + 1,
                            effective=False,
                            decision=ReadinessDecision.PENDING_REVIEW.value,
                            checks=stale_checks,
                            reason="用例范围或要素变更，原有效准入结论已失效待复审",
                            updated_at=now,
                        )
                    )
                if row["status"] in {
                    UseCaseStatus.ADMITTED.value,
                    UseCaseStatus.PILOTING.value,
                    UseCaseStatus.OPERATING.value,
                }:
                    updates["status"] = UseCaseStatus.PENDING_VERIFICATION.value
            connection.execute(
                store.use_case.update()
                .where(
                    store.use_case.c.environment_id == scope["environment"],
                    store.use_case.c.organization_id == scope["organization"],
                    store.use_case.c.use_case_id == str(use_case_id),
                )
                .values(**updates)
            )
            self._audit(
                connection,
                context,
                resource_id=use_case_id,
                event_type="use_case_state_changed",
                object_ref=f"readiness.use_case/{use_case_id}",
                object_version=next_version,
                evidence=[str(use_case_id)],
            )
            view = self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="patchUseCase",
                key=key,
                digest=digest,
                resource_id=use_case_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def review_use_case(
        self,
        context: TrustedExecutionContext,
        use_case_id: UUID,
        body: PlanningReviewInput,
        expected_version: str | None,
        key: str,
    ) -> UseCaseView:
        self._require_action(context, "use_case.review")
        digest = parameter_digest({"use_case_id": str(use_case_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        status_map = {
            "CONTINUE": UseCaseStatus.PENDING_VERIFICATION.value,
            "REQUEST_CHANGES": UseCaseStatus.PENDING_DIAGNOSIS.value,
            "DEFER": UseCaseStatus.PAUSED.value,
            "REJECT": UseCaseStatus.EXITING.value,
        }
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "reviewUseCase", key, digest)
            if replay is not None:
                return UseCaseView.model_validate(replay)
            row = self._use_case_row(connection, scope, use_case_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "用例版本已更新，请重新读取")
            next_version = int(row["version"]) + 1
            connection.execute(
                store.use_case.update()
                .where(
                    store.use_case.c.environment_id == scope["environment"],
                    store.use_case.c.organization_id == scope["organization"],
                    store.use_case.c.use_case_id == str(use_case_id),
                )
                .values(
                    version=next_version,
                    status=status_map[body.decision],
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=use_case_id,
                event_type="use_case_state_changed",
                object_ref=f"readiness.use_case/{use_case_id}",
                object_version=next_version,
                evidence=body.evidence_refs,
            )
            view = self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="reviewUseCase",
                key=key,
                digest=digest,
                resource_id=use_case_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def approve_use_case(
        self,
        context: TrustedExecutionContext,
        use_case_id: UUID,
        body: PlanningApproveInput,
        expected_version: str | None,
        key: str,
    ) -> UseCaseView:
        self._require_action(context, "use_case.approve")
        if body.readiness_ref is None:
            raise ReadinessFailure(422, "READINESS_REF_REQUIRED", "批准用例准入必须提供就绪记录编号")
        digest = parameter_digest({"use_case_id": str(use_case_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "approveUseCase", key, digest)
            if replay is not None:
                return UseCaseView.model_validate(replay)
            row = self._use_case_row(connection, scope, use_case_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "用例版本已更新，请重新读取")
            readiness_row = self._readiness_row(connection, scope, body.readiness_ref, for_update=False)
            if str(readiness_row["use_case_id"]) != str(use_case_id):
                raise ReadinessFailure(422, "READINESS_USE_CASE_MISMATCH", "就绪记录不属于当前用例")
            if body.readiness_revision is not None and str(readiness_row["revision"]) != body.readiness_revision:
                raise ReadinessFailure(409, "READINESS_REVISION_MISMATCH", "就绪记录修订版本不匹配")
            if not readiness_row["effective"] or readiness_row["decision"] != ReadinessDecision.APPROVED.value:
                raise ReadinessFailure(409, "READINESS_NOT_APPROVED", "对应就绪记录尚未生效批准，不能准入用例")
            next_version = int(row["version"]) + 1
            connection.execute(
                store.use_case.update()
                .where(
                    store.use_case.c.environment_id == scope["environment"],
                    store.use_case.c.organization_id == scope["organization"],
                    store.use_case.c.use_case_id == str(use_case_id),
                )
                .values(
                    version=next_version,
                    status=UseCaseStatus.ADMITTED.value,
                    readiness_ref=str(body.readiness_ref),
                    decision_ref=str(readiness_row["decision_ref"] or store.new_id()),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=use_case_id,
                event_type="use_case_state_changed",
                object_ref=f"readiness.use_case/{use_case_id}",
                object_version=next_version,
                evidence=[str(body.readiness_ref), *body.evidence_refs],
            )
            view = self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="approveUseCase",
                key=key,
                digest=digest,
                resource_id=use_case_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def exit_use_case(
        self,
        context: TrustedExecutionContext,
        use_case_id: UUID,
        body: PlanningExitInput,
        expected_version: str | None,
        key: str,
    ) -> UseCaseView:
        self._require_action(context, "use_case.exit")
        digest = parameter_digest({"use_case_id": str(use_case_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "exitUseCase", key, digest)
            if replay is not None:
                return UseCaseView.model_validate(replay)
            row = self._use_case_row(connection, scope, use_case_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "用例版本已更新，请重新读取")
            next_status = UseCaseStatus.EXITED.value if body.handoff_refs else UseCaseStatus.EXITING.value
            next_version = int(row["version"]) + 1
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.use_case_id == str(use_case_id),
                    store.readiness_record.c.effective.is_(True),
                )
                .values(
                    effective=False,
                    exit_request_ref=str(body.open_items_snapshot_ref),
                    updated_at=now,
                )
            )
            connection.execute(
                store.use_case.update()
                .where(
                    store.use_case.c.environment_id == scope["environment"],
                    store.use_case.c.organization_id == scope["organization"],
                    store.use_case.c.use_case_id == str(use_case_id),
                )
                .values(
                    version=next_version,
                    status=next_status,
                    exit_request_ref=str(body.open_items_snapshot_ref),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=use_case_id,
                event_type="use_case_state_changed",
                object_ref=f"readiness.use_case/{use_case_id}",
                object_version=next_version,
                evidence=[str(body.open_items_snapshot_ref), *body.evidence_refs],
            )
            view = self._use_case_view(
                self._use_case_row(connection, scope, use_case_id, for_update=False)
            )
            self._remember(
                connection,
                context,
                operation="exitUseCase",
                key=key,
                digest=digest,
                resource_id=use_case_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_readiness(
        self,
        context: TrustedExecutionContext,
        *,
        use_case_id: UUID | None = None,
        decision: ReadinessDecision | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> ReadinessPage:
        self._require_action(context, "readiness.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.readiness_record).where(
                store.readiness_record.c.environment_id == scope["environment"],
                store.readiness_record.c.organization_id == scope["organization"],
            )
            if use_case_id is not None:
                statement = statement.where(store.readiness_record.c.use_case_id == str(use_case_id))
            if decision is not None:
                statement = statement.where(store.readiness_record.c.decision == decision.value)
            total = len(connection.execute(statement).all())
            rows = (
                connection.execute(
                    statement.order_by(
                        store.readiness_record.c.effective.desc(),
                        store.readiness_record.c.revision.desc(),
                        store.readiness_record.c.updated_at.desc(),
                    )
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            uc_cache: dict[str, RowMapping | None] = {}
            items: list[ReadinessView] = []
            for row in rows:
                uc_id = str(row["use_case_id"])
                if uc_id not in uc_cache:
                    uc_cache[uc_id] = (
                        connection.execute(
                            select(store.use_case).where(
                                store.use_case.c.environment_id == scope["environment"],
                                store.use_case.c.organization_id == scope["organization"],
                                store.use_case.c.use_case_id == uc_id,
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                items.append(self._readiness_view(row, uc_cache[uc_id]))
            next_cursor = str(offset + limit) if offset + limit < total else None
            return ReadinessPage(
                items=items, next_cursor=next_cursor, total=total, as_of=datetime.now(UTC)
            )

    def get_readiness(self, context: TrustedExecutionContext, readiness_id: UUID) -> ReadinessView:
        self._require_action(context, "readiness.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = self._readiness_row(connection, scope, readiness_id, for_update=False)
            uc_row = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=False
            )
            return self._readiness_view(row, uc_row)

    def create_readiness(
        self, context: TrustedExecutionContext, body: ReadinessCreateInput, key: str
    ) -> ReadinessView:
        self._require_action(context, "readiness.create")
        digest = parameter_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        readiness_id = store.new_id()
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "createReadiness", key, digest)
            if replay is not None:
                return ReadinessView.model_validate(replay)
            uc_row = self._use_case_row(connection, scope, body.use_case_id, for_update=True)
            revision_num = int(body.revision)
            duplicate_rev = connection.execute(
                select(store.readiness_record.c.readiness_id).where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.use_case_id == str(body.use_case_id),
                    store.readiness_record.c.revision == revision_num,
                )
            ).first()
            if duplicate_rev is not None:
                raise ReadinessFailure(
                    409, "READINESS_REVISION_CONFLICT", f"该用例的就绪修订版本 v{revision_num} 已存在"
                )
            normalized = self._normalize_checks(body.checks, now=now)
            checks = [ReadinessCheckResult.model_validate(item) for item in normalized]
            use_case_def = UseCaseDefinition.model_validate(uc_row["definition"])
            missing = self._missing_conditions(use_case_def, checks, valid_until=body.valid_until, now=now)
            initial_decision = (
                ReadinessDecision.PENDING_REVIEW.value
                if not missing
                else ReadinessDecision.PENDING_EVIDENCE.value
            )
            connection.execute(
                store.readiness_record.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    readiness_id=str(readiness_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    use_case_id=str(body.use_case_id),
                    revision=revision_num,
                    owner_id=str(body.owner_id),
                    scope_ref=str(body.scope_ref),
                    evidence_ref=str(body.evidence_ref),
                    checks=normalized,
                    decision=initial_decision,
                    decision_ref=None,
                    effective=False,
                    valid_until=body.valid_until,
                    scope_version_label=body.scope_version_label,
                    reason=None,
                    exit_request_ref=None,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=readiness_id,
                event_type="readiness_created",
                object_ref=f"readiness.readiness_record/{readiness_id}",
                object_version=1,
                evidence=[str(body.use_case_id), str(body.evidence_ref)],
            )
            row = self._readiness_row(connection, scope, readiness_id, for_update=False)
            view = self._readiness_view(row, uc_row)
            self._remember(
                connection,
                context,
                operation="createReadiness",
                key=key,
                digest=digest,
                resource_id=readiness_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def patch_readiness(
        self,
        context: TrustedExecutionContext,
        readiness_id: UUID,
        body: ReadinessPatchInput,
        expected_version: str | None,
        key: str,
    ) -> ReadinessView:
        self._require_action(context, "readiness.update")
        digest = parameter_digest({"readiness_id": str(readiness_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "patchReadiness", key, digest)
            if replay is not None:
                return ReadinessView.model_validate(replay)
            row = self._readiness_row(connection, scope, readiness_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "就绪记录版本已更新，请重新读取")
            uc_row = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=True
            )
            next_version = int(row["version"]) + 1
            updates: dict[str, Any] = {"version": next_version, "updated_at": now}
            if body.owner_id is not None:
                updates["owner_id"] = str(body.owner_id)
            if body.scope_ref is not None:
                updates["scope_ref"] = str(body.scope_ref)
            if body.evidence_ref is not None:
                updates["evidence_ref"] = str(body.evidence_ref)
            if body.scope_version_label is not None:
                updates["scope_version_label"] = body.scope_version_label
            if body.valid_until is not None:
                updates["valid_until"] = body.valid_until
            if body.checks is not None:
                updates["checks"] = self._normalize_checks(body.checks, now=now)
                updates["effective"] = False
                checks = [ReadinessCheckResult.model_validate(item) for item in updates["checks"]]
                use_case_def = UseCaseDefinition.model_validate(uc_row["definition"])
                missing = self._missing_conditions(
                    use_case_def,
                    checks,
                    valid_until=body.valid_until or (None if row["valid_until"] is None else self._time(row["valid_until"])),
                    now=now,
                )
                updates["decision"] = (
                    ReadinessDecision.PENDING_REVIEW.value
                    if not missing
                    else ReadinessDecision.PENDING_EVIDENCE.value
                )
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.readiness_id == str(readiness_id),
                )
                .values(**updates)
            )
            self._audit(
                connection,
                context,
                resource_id=readiness_id,
                event_type="readiness_updated",
                object_ref=f"readiness.readiness_record/{readiness_id}",
                object_version=next_version,
                evidence=[str(row["evidence_ref"])],
            )
            updated_row = self._readiness_row(connection, scope, readiness_id, for_update=False)
            view = self._readiness_view(updated_row, uc_row)
            self._remember(
                connection,
                context,
                operation="patchReadiness",
                key=key,
                digest=digest,
                resource_id=readiness_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def review_readiness(
        self,
        context: TrustedExecutionContext,
        readiness_id: UUID,
        body: PlanningReviewInput,
        expected_version: str | None,
        key: str,
    ) -> ReadinessView:
        self._require_action(context, "readiness.review")
        digest = parameter_digest({"readiness_id": str(readiness_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        decision_map = {
            "CONTINUE": ReadinessDecision.PENDING_REVIEW.value,
            "REQUEST_CHANGES": ReadinessDecision.PENDING_EVIDENCE.value,
            "DEFER": ReadinessDecision.PENDING_REVIEW.value,
            "REJECT": ReadinessDecision.REJECTED.value,
        }
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "reviewReadiness", key, digest)
            if replay is not None:
                return ReadinessView.model_validate(replay)
            row = self._readiness_row(connection, scope, readiness_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "就绪记录版本已更新，请重新读取")
            uc_row = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=True
            )
            next_version = int(row["version"]) + 1
            target_decision = decision_map[body.decision]
            updates: dict[str, Any] = {
                "version": next_version,
                "decision": target_decision,
                "reason": body.reason,
                "updated_at": now,
            }
            if body.decision in {"REQUEST_CHANGES", "REJECT"}:
                updates["effective"] = False
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.readiness_id == str(readiness_id),
                )
                .values(**updates)
            )
            self._audit(
                connection,
                context,
                resource_id=readiness_id,
                event_type="readiness_reviewed",
                object_ref=f"readiness.readiness_record/{readiness_id}",
                object_version=next_version,
                evidence=body.evidence_refs,
            )
            updated = self._readiness_row(connection, scope, readiness_id, for_update=False)
            view = self._readiness_view(updated, uc_row)
            self._remember(
                connection,
                context,
                operation="reviewReadiness",
                key=key,
                digest=digest,
                resource_id=readiness_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def approve_readiness(
        self,
        context: TrustedExecutionContext,
        readiness_id: UUID,
        body: PlanningApproveInput,
        expected_version: str | None,
        key: str,
    ) -> ReadinessView:
        self._require_action(context, "readiness.approve")
        digest = parameter_digest({"readiness_id": str(readiness_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "approveReadiness", key, digest)
            if replay is not None:
                return ReadinessView.model_validate(replay)
            row = self._readiness_row(connection, scope, readiness_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "就绪记录版本已更新，请重新读取")
            if body.readiness_revision is not None and str(row["revision"]) != body.readiness_revision:
                raise ReadinessFailure(409, "READINESS_REVISION_MISMATCH", "就绪记录修订版本不匹配")
            uc_row = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=True
            )
            checks = [ReadinessCheckResult.model_validate(item) for item in row["checks"]]
            use_case_def = UseCaseDefinition.model_validate(uc_row["definition"])
            valid_until = (
                body.valid_until
                if body.valid_until is not None
                else (None if row["valid_until"] is None else self._time(row["valid_until"]))
            )
            missing = self._missing_conditions(use_case_def, checks, valid_until=valid_until, now=now)
            if missing:
                raise ReadinessFailure(
                    409,
                    "READINESS_CHECKS_INCOMPLETE",
                    "准入条件尚不完整，无法批准生效：" + "；".join(missing),
                )
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.use_case_id == str(row["use_case_id"]),
                    store.readiness_record.c.effective.is_(True),
                    store.readiness_record.c.readiness_id != str(readiness_id),
                )
                .values(effective=False, updated_at=now)
            )
            next_version = int(row["version"]) + 1
            decision_ref = store.new_id()
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.readiness_id == str(readiness_id),
                )
                .values(
                    version=next_version,
                    decision=ReadinessDecision.APPROVED.value,
                    decision_ref=str(decision_ref),
                    effective=True,
                    valid_until=valid_until,
                    scope_version_label=(
                        body.scope_version_label
                        if body.scope_version_label is not None
                        else row["scope_version_label"]
                    ),
                    reason=body.reason,
                    updated_at=now,
                )
            )
            uc_next_version = int(uc_row["version"]) + 1
            connection.execute(
                store.use_case.update()
                .where(
                    store.use_case.c.environment_id == scope["environment"],
                    store.use_case.c.organization_id == scope["organization"],
                    store.use_case.c.use_case_id == str(row["use_case_id"]),
                )
                .values(
                    version=uc_next_version,
                    readiness_ref=str(readiness_id),
                    decision_ref=str(decision_ref),
                    status=UseCaseStatus.ADMITTED.value,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=readiness_id,
                event_type="readiness_reviewed",
                object_ref=f"readiness.readiness_record/{readiness_id}",
                object_version=next_version,
                evidence=body.evidence_refs,
            )
            self._audit(
                connection,
                context,
                resource_id=self._uuid(row["use_case_id"]),
                event_type="use_case_state_changed",
                object_ref=f"readiness.use_case/{row['use_case_id']}",
                object_version=uc_next_version,
                evidence=[str(readiness_id), *body.evidence_refs],
            )
            updated_row = self._readiness_row(connection, scope, readiness_id, for_update=False)
            updated_uc = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=False
            )
            view = self._readiness_view(updated_row, updated_uc)
            self._remember(
                connection,
                context,
                operation="approveReadiness",
                key=key,
                digest=digest,
                resource_id=readiness_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def exit_readiness(
        self,
        context: TrustedExecutionContext,
        readiness_id: UUID,
        body: PlanningExitInput,
        expected_version: str | None,
        key: str,
    ) -> ReadinessView:
        self._require_action(context, "readiness.exit")
        digest = parameter_digest({"readiness_id": str(readiness_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "exitReadiness", key, digest)
            if replay is not None:
                return ReadinessView.model_validate(replay)
            row = self._readiness_row(connection, scope, readiness_id, for_update=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise ReadinessFailure(409, "VERSION_CONFLICT", "就绪记录版本已更新，请重新读取")
            uc_row = self._use_case_row(
                connection, scope, self._uuid(row["use_case_id"]), for_update=True
            )
            next_version = int(row["version"]) + 1
            connection.execute(
                store.readiness_record.update()
                .where(
                    store.readiness_record.c.environment_id == scope["environment"],
                    store.readiness_record.c.organization_id == scope["organization"],
                    store.readiness_record.c.readiness_id == str(readiness_id),
                )
                .values(
                    version=next_version,
                    effective=False,
                    decision=ReadinessDecision.REJECTED.value,
                    exit_request_ref=str(body.open_items_snapshot_ref),
                    reason=body.reason,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=readiness_id,
                event_type="readiness_reviewed",
                object_ref=f"readiness.readiness_record/{readiness_id}",
                object_version=next_version,
                evidence=[str(body.open_items_snapshot_ref), *body.evidence_refs],
            )
            updated = self._readiness_row(connection, scope, readiness_id, for_update=False)
            view = self._readiness_view(updated, uc_row)
            self._remember(
                connection,
                context,
                operation="exitReadiness",
                key=key,
                digest=digest,
                resource_id=readiness_id,
                version=next_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_resource_decisions(
        self, context: TrustedExecutionContext, use_case_id: UUID
    ) -> ResourceDecisionPage:
        self._require_action(context, "use_case.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            self._use_case_row(connection, scope, use_case_id, for_update=False)
            rows = (
                connection.execute(
                    select(store.resource_decision)
                    .where(
                        store.resource_decision.c.environment_id == scope["environment"],
                        store.resource_decision.c.organization_id == scope["organization"],
                        store.resource_decision.c.use_case_id == str(use_case_id),
                    )
                    .order_by(store.resource_decision.c.decided_at.desc())
                )
                .mappings()
                .all()
            )
            items = [self._resource_decision_view(row) for row in rows]
            return ResourceDecisionPage(items=items, total=len(items), as_of=datetime.now(UTC))

    def _resource_decision_view(self, row: RowMapping) -> ResourceDecisionView:
        decided_by = self._uuid(row["decided_by"])
        return ResourceDecisionView(
            environment_id=self._uuid(row["environment_id"]),
            organization_id=self._uuid(row["organization_id"]),
            decision_id=self._uuid(row["decision_id"]),
            use_case_id=self._uuid(row["use_case_id"]),
            affected_use_case_ids=[self._uuid(item) for item in row["affected_use_case_ids"]],
            decision_type=str(row["decision_type"]),
            allocation_summary=str(row["allocation_summary"]),
            reason=str(row["reason"]),
            evidence_refs=[str(item) for item in row["evidence_refs"]],
            decided_by=decided_by,
            decided_by_name=self._name_for(decided_by),
            decided_at=self._time(row["decided_at"]),
        )

    def create_resource_decision(
        self,
        context: TrustedExecutionContext,
        use_case_id: UUID,
        body: ResourceDecisionInput,
        key: str,
    ) -> ResourceDecisionView:
        self._require_action(context, "use_case.review")
        digest = parameter_digest({"use_case_id": str(use_case_id), "body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        decision_id = store.new_id()
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "createResourceDecision", key, digest)
            if replay is not None:
                return ResourceDecisionView.model_validate(replay)
            self._use_case_row(connection, scope, use_case_id, for_update=True)
            affected_ids = list(dict.fromkeys([str(use_case_id), *(str(item) for item in body.affected_use_case_ids)]))
            for target_id in affected_ids:
                self._use_case_row(connection, scope, UUID(target_id), for_update=False)
            connection.execute(
                store.resource_decision.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    decision_id=str(decision_id),
                    use_case_id=str(use_case_id),
                    affected_use_case_ids=affected_ids,
                    decision_type=body.decision_type,
                    allocation_summary=body.allocation_summary,
                    reason=body.reason,
                    evidence_refs=body.evidence_refs,
                    decided_by=str(context.executor_id),
                    decided_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=decision_id,
                event_type="readiness_resource_decided",
                object_ref=f"readiness.resource_decision/{decision_id}",
                object_version=1,
                evidence=body.evidence_refs,
            )
            row = (
                connection.execute(
                    select(store.resource_decision).where(
                        store.resource_decision.c.environment_id == scope["environment"],
                        store.resource_decision.c.organization_id == scope["organization"],
                        store.resource_decision.c.decision_id == str(decision_id),
                    )
                )
                .mappings()
                .one()
            )
            view = self._resource_decision_view(row)
            self._remember(
                connection,
                context,
                operation="createResourceDecision",
                key=key,
                digest=digest,
                resource_id=decision_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def belongs_to_opportunity(
        self, context: TrustedExecutionContext, opportunity_id: UUID, readiness_id: UUID
    ) -> bool:
        use_case = store.use_case
        readiness = store.readiness_record
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return connection.scalar(select(readiness.c.readiness_id).join(
                use_case,
                (use_case.c.environment_id == readiness.c.environment_id)
                & (use_case.c.organization_id == readiness.c.organization_id)
                & (use_case.c.use_case_id == readiness.c.use_case_id),
            ).where(
                readiness.c.environment_id == scope["environment"],
                readiness.c.organization_id == scope["organization"],
                readiness.c.readiness_id == str(readiness_id),
                use_case.c.opportunity_id == str(opportunity_id),
                use_case.c.readiness_ref == readiness.c.readiness_id,
            )) is not None

    def read_snapshot(
        self,
        context: TrustedExecutionContext,
        readiness_ref: UUID,
        revision: str | None,
    ) -> ReadinessSnapshot | None:
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.readiness_record).where(
                        store.readiness_record.c.environment_id == scope["environment"],
                        store.readiness_record.c.organization_id == scope["organization"],
                        store.readiness_record.c.readiness_id == str(readiness_ref),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            uc_row = (
                connection.execute(
                    select(store.use_case).where(
                        store.use_case.c.environment_id == scope["environment"],
                        store.use_case.c.organization_id == scope["organization"],
                        store.use_case.c.use_case_id == str(row["use_case_id"]),
                    )
                )
                .mappings()
                .one_or_none()
            )
            view = self._readiness_view(row, uc_row)
            if revision is not None and view.revision != str(revision):
                return ReadinessSnapshot(
                    "PENDING_REVIEW",
                    (f"当前引用修订版本 v{revision} 与现行版本 v{view.revision} 不一致",),
                )
            if not view.effective and view.decision == ReadinessDecision.APPROVED:
                return ReadinessSnapshot(
                    "PENDING_REVIEW",
                    tuple(view.missing_conditions) or ("该准入记录已被新修订替代或失效，请引用当前有效版本",),
                )
            return ReadinessSnapshot(view.decision.value, tuple(view.missing_conditions))


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    env = str(environment_id)
    org = str(organization_id)
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :env, true), "
                "set_config('senly.organization_id', :org, true)"
            ),
            {"env": env, "org": org},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.use_case)
            .where(
                store.use_case.c.environment_id == env,
                store.use_case.c.organization_id == org,
            )
        ).scalar_one()
        if int(existing) > 0:
            return

        uc_report_id = uuid5(organization_id, "SIMULATED:readiness:use_case:SCENE-REPORT")
        rd_report_id = uuid5(organization_id, "SIMULATED:readiness:record:SCENE-REPORT:v1")
        uc_inv_id = uuid5(organization_id, "SIMULATED:readiness:use_case:SCENE-INV")
        rd_inv_id = uuid5(organization_id, "SIMULATED:readiness:record:SCENE-INV:v1")
        decision_ref = uuid5(organization_id, "SIMULATED:readiness:decision:SCENE-REPORT:v1")

        report_def = UseCaseDefinition(
            five_elements=FiveElements(
                user_type="门店店长 / 区域运营主管",
                interface="B03 / H01 经营日报入口",
                decision="识别昨日异常门店并生成责任核对事项",
                decision_inputs=["ERP 日结销售口径 v1.6", "门店退款完成时点"],
                action="生成日报核对摘要并交接责任门店跟进",
            ),
            trigger="每日 08:30 门店日结数据核验完成后触发",
            process_ref=uuid5(organization_id, "SIMULATED:process:SCENE-REPORT"),
            exception_rules_ref=uuid5(organization_id, "SIMULATED:rules:SCENE-REPORT"),
            final_receiver_id=actor_id,
            business_completion_ref=uuid5(organization_id, "SIMULATED:completion:SCENE-REPORT"),
            diagnosis=UseCaseDiagnosis(
                personnel=DiagnosticFinding(
                    state="Known",
                    finding="区域运营主管与门店店长已完成基线口径培训",
                    evidence_refs=["EVI-REPORT-PERSONNEL-v1"],
                ),
                collaboration=DiagnosticFinding(
                    state="Known",
                    finding="异常核对单由 FR30 cases 交接门店与运营跟进",
                    evidence_refs=["EVI-REPORT-COLLAB-v1"],
                ),
                technology=DiagnosticFinding(
                    state="Known",
                    finding="已通过 SIMULATED ERP 日结汇总与 FR10 语义口径接入",
                    evidence_refs=["EVI-REPORT-TECH-v1"],
                ),
            ),
            baseline_ref=uuid5(organization_id, "SIMULATED:baseline:SCENE-REPORT"),
            sample_dataset_ref=uuid5(organization_id, "SIMULATED:sample:SCENE-REPORT"),
            acceptance_scope_ref=uuid5(organization_id, "SIMULATED:acceptance_scope:SCENE-REPORT"),
            responsibility_ref=uuid5(organization_id, "SIMULATED:responsibility:SCENE-REPORT"),
            resource_plan_ref=uuid5(organization_id, "SIMULATED:resource_plan:SCENE-REPORT"),
            dev_maintainer="平台工程维护组（SIMULATED）",
            receiver_scope="广东 128 家门店（v2.4.1 模拟基线）",
            monthly_budget_yuan=Decimal("4000"),
            budget_basis="SIMULATED CP01 模型日结汇总调用与平台运营维护预算",
            evidence_ref="EVI-REPORT-v1.2",
            notes="由昨日结算数据形成可核对的日报，异常项进入责任事项。",
        )
        satisfied_checks = [
            ReadinessCheckResult(
                kind=kind,
                kind_label=CHECK_KIND_LABELS[kind],
                status=ReadinessCheckStatus.SATISFIED,
                evidence_refs=[f"EVI-REPORT-{kind.value.lower()}-v1.2"],
                owner_id=actor_id,
                checked_at=now,
                expires_at=now + timedelta(days=180),
                reason=f"{CHECK_KIND_LABELS[kind]}已完成模拟核验",
            ).model_dump(mode="json")
            for kind in ReadinessCheckKind
        ]
        connection.execute(
            store.use_case.insert().values(
                environment_id=env,
                organization_id=org,
                use_case_id=str(uc_report_id),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                opportunity_id=str(uuid5(organization_id, "SIMULATED:opp:SCENE-REPORT")),
                scene_code="SCENE-REPORT",
                title="门店经营日报",
                owner_id=str(actor_id),
                scope_ref=org,
                status=UseCaseStatus.ADMITTED.value,
                definition=report_def.model_dump(mode="json"),
                readiness_ref=str(rd_report_id),
                decision_ref=str(decision_ref),
                exit_request_ref=None,
            )
        )
        connection.execute(
            store.readiness_record.insert().values(
                environment_id=env,
                organization_id=org,
                readiness_id=str(rd_report_id),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                use_case_id=str(uc_report_id),
                revision=1,
                owner_id=str(actor_id),
                scope_ref=org,
                evidence_ref=str(uuid5(organization_id, "SIMULATED:evi:SCENE-REPORT")),
                checks=satisfied_checks,
                decision=ReadinessDecision.APPROVED.value,
                decision_ref=str(decision_ref),
                effective=True,
                valid_until=now + timedelta(days=180),
                scope_version_label="广东 128 家门店 / v2.4.1",
                reason="SIMULATED 基线核验通过（生产门店接入需另行补齐真实 ENV02 许可）",
                exit_request_ref=None,
            )
        )

        inv_def = UseCaseDefinition(
            five_elements=FiveElements(
                user_type="门店采购专员 / 供应链审批岗位",
                interface="B03 / R03 库存调拨审批入口",
                decision="计算缺货调拨建议并提交原审批",
                decision_inputs=["门店库存快照", "近7天日均销量", "RULE-INV-1.0"],
                action="经人工确认后在 SIMULATED ERP/WMS 建立调拨单",
            ),
            trigger="可用库存低于安全库存阈值时触发",
            final_receiver_id=actor_id,
            diagnosis=UseCaseDiagnosis(
                personnel=DiagnosticFinding(
                    state="Known",
                    finding="供应链审批责任人已到位",
                    evidence_refs=["EVI-INV-PERSONNEL-v1"],
                ),
                collaboration=DiagnosticFinding(
                    state="Known",
                    finding="R03 人工审批挂起与原单恢复链路已就绪",
                    evidence_refs=["EVI-INV-COLLAB-v1"],
                ),
                technology=DiagnosticFinding(
                    state="Unknown",
                    finding=None,
                    evidence_refs=[],
                ),
            ),
            acceptance_scope_ref=uuid5(organization_id, "SIMULATED:acceptance_scope:SCENE-INV"),
            responsibility_ref=uuid5(organization_id, "SIMULATED:responsibility:SCENE-INV"),
            resource_plan_ref=uuid5(organization_id, "SIMULATED:resource_plan:SCENE-INV"),
            dev_maintainer="供应链工程组（SIMULATED）",
            receiver_scope="广州核心试点仓与门店（待真实 ERP 写回接口）",
            monthly_budget_yuan=Decimal("6500"),
            budget_basis="需补充真实 ENV02 ERP 写回许可与真实样本集",
            evidence_ref="EVI-INV-v1.0",
            notes="当前运行于 SIMULATED 适配，缺少真实企业 ERP 接口授权暂不标记运营准入。",
        )
        pending_checks: list[dict[str, Any]] = []
        for kind in ReadinessCheckKind:
            if kind in {ReadinessCheckKind.INTERFACE, ReadinessCheckKind.REAL_SAMPLES}:
                pending_checks.append(
                    ReadinessCheckResult(
                        kind=kind,
                        kind_label=CHECK_KIND_LABELS[kind],
                        status=ReadinessCheckStatus.MISSING,
                        evidence_refs=[],
                        owner_id=None,
                        checked_at=None,
                        expires_at=None,
                        reason=f"尚未接入真实 ENV02 {CHECK_KIND_LABELS[kind]}",
                    ).model_dump(mode="json")
                )
            else:
                pending_checks.append(
                    ReadinessCheckResult(
                        kind=kind,
                        kind_label=CHECK_KIND_LABELS[kind],
                        status=ReadinessCheckStatus.SATISFIED,
                        evidence_refs=[f"EVI-INV-{kind.value.lower()}-v1.0"],
                        owner_id=actor_id,
                        checked_at=now,
                        expires_at=now + timedelta(days=90),
                        reason=f"{CHECK_KIND_LABELS[kind]}已完成模拟核验",
                    ).model_dump(mode="json")
                )
        connection.execute(
            store.use_case.insert().values(
                environment_id=env,
                organization_id=org,
                use_case_id=str(uc_inv_id),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                opportunity_id=str(uuid5(organization_id, "SIMULATED:opp:SCENE-INV")),
                scene_code="SCENE-INV",
                title="库存异常助手",
                owner_id=str(actor_id),
                scope_ref=org,
                status=UseCaseStatus.PENDING_VERIFICATION.value,
                definition=inv_def.model_dump(mode="json"),
                readiness_ref=str(rd_inv_id),
                decision_ref=None,
                exit_request_ref=None,
            )
        )
        connection.execute(
            store.readiness_record.insert().values(
                environment_id=env,
                organization_id=org,
                readiness_id=str(rd_inv_id),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                use_case_id=str(uc_inv_id),
                revision=1,
                owner_id=str(actor_id),
                scope_ref=org,
                evidence_ref=str(uuid5(organization_id, "SIMULATED:evi:SCENE-INV")),
                checks=pending_checks,
                decision=ReadinessDecision.PENDING_EVIDENCE.value,
                decision_ref=None,
                effective=False,
                valid_until=None,
                scope_version_label="广州试点仓与门店 / SIMULATED",
                reason="等待真实 ERP 接口许可与真实样本集核验",
                exit_request_ref=None,
            )
        )
