from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import text

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.pharmacy import store
from senly.pharmacy.models import (
    IntakeInput,
    IntakeResult,
    MaterialCreateInput,
    MaterialView,
    PharmacyFailureCode,
    QueryCheck,
    QueryInput,
    QueryResult,
    ReviewConclusion,
    ReviewContext,
    ReviewCreateInput,
    ReviewDecision,
    ReviewView,
    TaskCreateInput,
    TaskPage,
    TaskStatus,
    TaskView,
)


class PharmacyFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class PharmacyService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Any | None = None,
        content_reader: Callable[[TrustedExecutionContext, UUID], tuple[str, str, str]]
        | None = None,
        material_extractor: Callable[[TrustedExecutionContext, str, str, str, str], dict[str, Any]]
        | None = None,
        default_pharmacist: Callable[[], tuple[UUID, str]] | None = None,
        on_task_created: Callable[[TrustedExecutionContext, TaskView, MaterialView], str | None]
        | None = None,
        on_review_created: Callable[
            [TrustedExecutionContext, TaskView, MaterialView, ReviewView], None
        ]
        | None = None,
        on_task_archived: Callable[[TrustedExecutionContext, TaskView], None] | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.content_reader = content_reader
        self.material_extractor = material_extractor
        self.default_pharmacist = default_pharmacist
        self.on_task_created = on_task_created
        self.on_review_created = on_review_created
        self.on_task_archived = on_task_archived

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
            raise PharmacyFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise PharmacyFailure(
                403, PharmacyFailureCode.DENIED.value, "当前请求超出授权动作"
            )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: str,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: list[str],
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=UUID(resource_id),
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=Outcome.Succeeded,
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
            raise PharmacyFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    @staticmethod
    def _time(value: Any) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError("时间字段类型无效")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    @staticmethod
    def _definition(body: BaseModel) -> dict[str, Any]:
        return body.model_dump(mode="json")

    def _task_view(self, row: RowMapping) -> TaskView:
        case_value = row["case_id"] if "case_id" in row else None
        return TaskView(
            task_id=str(row["task_id"]),
            task_number=str(row["task_number"]),
            subject=str(row["subject"]),
            purpose=str(row["purpose"]),
            material_id=None if row["material_id"] is None else str(row["material_id"]),
            case_id=None if case_value is None else str(case_value),
            pharmacist_id=str(row["pharmacist_id"]),
            pharmacist_name=str(row["pharmacist_name"]),
            status=str(row["status"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _material_view(self, row: RowMapping) -> MaterialView:
        extracted_raw = row["extracted_fields"] if "extracted_fields" in row else None
        extracted: dict[str, Any] | None = (
            {
                str(key): value
                for key, value in cast(Mapping[str, Any], extracted_raw).items()
            }
            if isinstance(extracted_raw, Mapping)
            else None
        )
        return MaterialView(
            material_id=str(row["material_id"]),
            material_name=str(row["material_name"]),
            material_version=str(row["material_version"]),
            kind=str(row["kind"]),
            scope=str(row["scope"]),
            source=str(row["source"]),
            document_ref=str(row["document_ref"]),
            pharmacist_id=str(row["pharmacist_id"]),
            pharmacist_name=str(row["pharmacist_name"]),
            version_status=str(row["version_status"]),
            conflict=str(row["conflict"]),
            extracted_fields=extracted,
            updated_at=self._time(row["updated_at"]),
        )

    def _task_row(
        self, connection: Connection, scope: dict[str, str], task_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.pharmacy_task).where(
            store.pharmacy_task.c.environment_id == scope["environment"],
            store.pharmacy_task.c.organization_id == scope["organization"],
            store.pharmacy_task.c.task_id == task_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise PharmacyFailure(
                404, PharmacyFailureCode.UNAVAILABLE.value, "当前范围没有对应药事任务"
            )
        return row

    def _material_row(
        self, connection: Connection, scope: dict[str, str], material_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.pharmacy_material).where(
            store.pharmacy_material.c.environment_id == scope["environment"],
            store.pharmacy_material.c.organization_id == scope["organization"],
            store.pharmacy_material.c.material_id == material_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise PharmacyFailure(
                404, PharmacyFailureCode.UNAVAILABLE.value, "当前范围没有对应药师资料"
            )
        return row

    def list_tasks(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> TaskPage:
        self._require_action(context, "pharmacy_task.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.pharmacy_task).where(
                store.pharmacy_task.c.environment_id == scope["environment"],
                store.pharmacy_task.c.organization_id == scope["organization"],
            )
            if status is not None and status != "全部":
                statement = statement.where(store.pharmacy_task.c.status == status)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.pharmacy_task.c.subject.like(pattern)
                    | store.pharmacy_task.c.task_number.like(pattern)
                )
            total = len(connection.execute(statement).mappings().all())
            rows = connection.execute(
                statement.order_by(store.pharmacy_task.c.created_at.desc())
                .offset(offset)
                .limit(limit)
            ).mappings().all()
            items = [self._task_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return TaskPage(items=items, next_cursor=next_cursor, total=total)

    def get_task(self, context: TrustedExecutionContext, task_id: str) -> TaskView:
        self._require_action(context, "pharmacy_task.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._task_view(self._task_row(connection, scope, task_id, lock=False))

    def create_task(
        self, context: TrustedExecutionContext, body: TaskCreateInput, key: str
    ) -> TaskView:
        self._require_action(context, "pharmacy_task.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_task", key, digest)
            if replay is not None:
                return TaskView.model_validate(replay)
            task_id = str(store.new_id())
            connection.execute(
                store.pharmacy_task.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    task_id=task_id,
                    task_number=body.task_number,
                    subject=body.subject,
                    purpose=body.purpose,
                    material_id=body.material_id,
                    pharmacist_id=body.pharmacist_id,
                    pharmacist_name=body.pharmacist_name,
                    status=TaskStatus.PENDING.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=task_id,
                event_type="pharmacy.task.created",
                object_ref=f"pharmacy:{task_id}",
                object_version=1,
                evidence=[],
            )
            view = self._task_view(self._task_row(connection, scope, task_id, lock=True))
            self._remember(
                connection,
                context,
                operation="create_task",
                key=key,
                digest=digest,
                resource_id=task_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def create_material(
        self, context: TrustedExecutionContext, body: MaterialCreateInput, key: str
    ) -> MaterialView:
        self._require_action(context, "pharmacy_material.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_material", key, digest)
            if replay is not None:
                return MaterialView.model_validate(replay)
            material_id = str(store.new_id())
            connection.execute(
                store.pharmacy_material.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    material_id=material_id,
                    material_name=body.material_name,
                    material_version=body.material_version,
                    kind=body.kind,
                    scope=body.scope,
                    source=body.source,
                    document_ref=body.document_ref,
                    pharmacist_id=body.pharmacist_id,
                    pharmacist_name=body.pharmacist_name,
                    version_status=body.version_status,
                    conflict=body.conflict,
                    updated_at=now,
                    created_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=material_id,
                event_type="pharmacy.material.created",
                object_ref=f"pharmacy:{material_id}",
                object_version=1,
                evidence=[body.document_ref],
            )
            view = self._material_view(
                self._material_row(connection, scope, material_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="create_material",
                key=key,
                digest=digest,
                resource_id=material_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def get_material(self, context: TrustedExecutionContext, material_id: str) -> MaterialView:
        self._require_action(context, "pharmacy_material.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._material_view(
                self._material_row(connection, scope, material_id, lock=False)
            )

    def query(
        self, context: TrustedExecutionContext, body: QueryInput
    ) -> QueryResult:
        self._require_action(context, "pharmacy_material.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            material_row = (
                connection.execute(
                    select(store.pharmacy_material)
                    .where(
                        store.pharmacy_material.c.environment_id == scope["environment"],
                        store.pharmacy_material.c.organization_id == scope["organization"],
                        store.pharmacy_material.c.kind == body.material_kind,
                    )
                    .order_by(store.pharmacy_material.c.updated_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if material_row is None:
                return QueryResult(
                    material=None,
                    task=None,
                    checks=[
                        QueryCheck(
                            name="资料对象",
                            detail="当前范围没有对应审核资料",
                            passed=False,
                        )
                    ],
                )
            material = self._material_view(material_row)
            task_row = (
                connection.execute(
                    select(store.pharmacy_task)
                    .where(
                        store.pharmacy_task.c.environment_id == scope["environment"],
                        store.pharmacy_task.c.organization_id == scope["organization"],
                        store.pharmacy_task.c.material_id == material.material_id,
                    )
                    .order_by(store.pharmacy_task.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            task = None if task_row is None else self._task_view(task_row)
            checks = [
                QueryCheck(
                    name="版本状态",
                    detail=material.version_status,
                    passed=material.version_status == "当前有效",
                ),
                QueryCheck(
                    name="资料冲突",
                    detail=material.conflict,
                    passed=material.conflict == "未发现版本冲突",
                ),
                QueryCheck(name="访问用途", detail=body.purpose, passed=True),
                QueryCheck(name="复核岗位", detail="药师", passed=True),
            ]
            return QueryResult(material=material, task=task, checks=checks)

    def get_review_context(
        self, context: TrustedExecutionContext, material_id: str
    ) -> ReviewContext:
        self._require_action(context, "pharmacy_review.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            material = self._material_view(
                self._material_row(connection, scope, material_id, lock=False)
            )
            task_row = (
                connection.execute(
                    select(store.pharmacy_task)
                    .where(
                        store.pharmacy_task.c.environment_id == scope["environment"],
                        store.pharmacy_task.c.organization_id == scope["organization"],
                        store.pharmacy_task.c.material_id == material_id,
                    )
                    .order_by(store.pharmacy_task.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if task_row is None:
                raise PharmacyFailure(
                    404, PharmacyFailureCode.UNAVAILABLE.value, "当前资料未关联药事任务"
                )
            task = self._task_view(task_row)
            review_row = (
                connection.execute(
                    select(store.pharmacy_review)
                    .where(
                        store.pharmacy_review.c.environment_id == scope["environment"],
                        store.pharmacy_review.c.organization_id == scope["organization"],
                        store.pharmacy_review.c.material_id == material_id,
                    )
                    .order_by(store.pharmacy_review.c.reviewed_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            review = None if review_row is None else self._review_view(review_row)
            return ReviewContext(material=material, task=task, review=review)

    def _review_view(self, row: RowMapping) -> ReviewView:
        return ReviewView(
            review_id=str(row["review_id"]),
            material_id=str(row["material_id"]),
            task_id=str(row["task_id"]),
            conclusion=str(row["conclusion"]),
            decision=str(row["decision"]),
            basis=str(row["basis"]),
            verified=bool(row["verified"]),
            transfer_position=None
            if row["transfer_position"] is None
            else str(row["transfer_position"]),
            reviewer_id=str(row["reviewer_id"]),
            reviewer_name=str(row["reviewer_name"]),
            reviewed_at=self._time(row["reviewed_at"]),
        )

    def create_review(
        self, context: TrustedExecutionContext, body: ReviewCreateInput, key: str
    ) -> ReviewView:
        self._require_action(context, "pharmacy_review.create")
        if not body.verified:
            raise PharmacyFailure(
                422, PharmacyFailureCode.INVALID.value, "需要核对当前对象、资料版本与授权范围"
            )
        if body.conclusion is ReviewConclusion.TRANSFER and not (
            body.transfer_position and body.transfer_position.strip()
        ):
            raise PharmacyFailure(
                422, PharmacyFailureCode.INVALID.value, "转交专业岗位需要指定接收岗位"
            )
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_review", key, digest)
            if replay is not None:
                return ReviewView.model_validate(replay)
            material = self._material_row(connection, scope, body.material_id, lock=True)
            if material["conflict"] != "未发现版本冲突" and (
                body.conclusion is ReviewConclusion.VERSION_CONSISTENT
            ):
                raise PharmacyFailure(
                    409,
                    PharmacyFailureCode.CONFLICT.value,
                    "资料存在冲突，不能确认版本一致",
                )
            task_row = (
                connection.execute(
                    select(store.pharmacy_task)
                    .where(
                        store.pharmacy_task.c.environment_id == scope["environment"],
                        store.pharmacy_task.c.organization_id == scope["organization"],
                        store.pharmacy_task.c.material_id == body.material_id,
                    )
                    .order_by(store.pharmacy_task.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if task_row is None:
                raise PharmacyFailure(
                    404, PharmacyFailureCode.UNAVAILABLE.value, "当前资料未关联药事任务"
                )
            review_id = str(store.new_id())
            connection.execute(
                store.pharmacy_review.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    review_id=review_id,
                    material_id=body.material_id,
                    task_id=str(task_row["task_id"]),
                    conclusion=body.conclusion.value,
                    decision=body.decision.value,
                    basis=body.basis,
                    verified=body.verified,
                    transfer_position=body.transfer_position,
                    reviewer_id=str(context.executor_id),
                    reviewer_name=self._name(context),
                    reviewed_at=now,
                )
            )
            status = self._status_for(body.conclusion, body.decision)
            connection.execute(
                store.pharmacy_task.update()
                .where(
                    store.pharmacy_task.c.task_id == task_row["task_id"],
                    store.pharmacy_task.c.environment_id == scope["environment"],
                    store.pharmacy_task.c.organization_id == scope["organization"],
                )
                .values(status=status, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=review_id,
                event_type="pharmacy.review.created",
                object_ref=f"pharmacy:{review_id}",
                object_version=1,
                evidence=[body.basis],
            )
            view = ReviewView(
                review_id=review_id,
                material_id=body.material_id,
                task_id=str(task_row["task_id"]),
                conclusion=body.conclusion.value,
                decision=body.decision.value,
                basis=body.basis,
                verified=body.verified,
                transfer_position=body.transfer_position,
                reviewer_id=str(context.executor_id),
                reviewer_name=self._name(context),
                reviewed_at=now,
            )
            self._remember(
                connection,
                context,
                operation="create_review",
                key=key,
                digest=digest,
                resource_id=review_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            material_view = self._material_view(material)
            updated_task_row = self._task_row(
                connection, scope, str(task_row["task_id"]), lock=False
            )
            updated_task_view = self._task_view(updated_task_row)
        if self.on_review_created is not None:
            self.on_review_created(context, updated_task_view, material_view, view)
        return view

    def intake_material(
        self, context: TrustedExecutionContext, body: IntakeInput, key: str
    ) -> IntakeResult:
        self._require_action(context, "pharmacy_material.create")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.connect() as connection:
            self._scope(connection, context)
            replay = self._replay(connection, context, "intake_material", key, digest)
            if replay is not None:
                return IntakeResult.model_validate(replay)
        if self.content_reader is None or self.material_extractor is None:
            raise PharmacyFailure(
                503, "PHARMACY_PIPELINE_UNAVAILABLE", "处方上传读取或模型提取服务未就绪"
            )
        doc_filename, media_type, doc_text = self.content_reader(context, body.document_id)
        resolved_filename = (
            body.filename.strip() if body.filename and body.filename.strip() else doc_filename
        )
        extraction_text = (
            f"{doc_text}\n\n补充说明：{body.notes.strip()}"
            if body.notes and body.notes.strip()
            else doc_text
        )
        extracted_fields = self.material_extractor(
            context, body.subject, body.material_kind, resolved_filename, extraction_text
        )
        raw_gaps = extracted_fields.get("gaps", [])
        gaps = (
            [str(item).strip() for item in cast(list[object], raw_gaps) if str(item).strip()]
            if isinstance(raw_gaps, list)
            else []
        )
        conflict = (
            "未发现版本冲突"
            if not gaps
            else ("存在缺口：" + "；".join(gaps))[:200]
        )
        if self.default_pharmacist is not None:
            pharmacist_id_uuid, pharmacist_name = self.default_pharmacist()
            pharmacist_id = str(pharmacist_id_uuid)
        else:
            pharmacist_id = str(context.initiator_id)
            pharmacist_name = self._name(context)

        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "intake_material", key, digest)
            if replay is not None:
                return IntakeResult.model_validate(replay)
            material_id = str(store.new_id())
            task_id = str(store.new_id())
            task_number = f"RX-{now.strftime('%Y%m%d')}-{uuid4().hex[:6].upper()}"
            document_ref = f"DOC-{str(body.document_id)[:8].upper()}"
            connection.execute(
                store.pharmacy_material.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    material_id=material_id,
                    material_name=body.subject,
                    material_version=f"v{now.strftime('%Y%m%d%H%M')}",
                    kind=body.material_kind,
                    scope=f"{media_type} · {resolved_filename}"[:200],
                    source=f"content:{body.document_id}",
                    document_ref=document_ref,
                    pharmacist_id=pharmacist_id,
                    pharmacist_name=pharmacist_name,
                    version_status="当前有效",
                    conflict=conflict,
                    extracted_fields=extracted_fields,
                    updated_at=now,
                    created_at=now,
                    created_by=str(context.executor_id),
                )
            )
            connection.execute(
                store.pharmacy_task.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    task_id=task_id,
                    task_number=task_number,
                    subject=body.subject,
                    purpose=context.purpose,
                    material_id=material_id,
                    case_id=None,
                    pharmacist_id=pharmacist_id,
                    pharmacist_name=pharmacist_name,
                    status=TaskStatus.PENDING_REVIEW.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=material_id,
                event_type="pharmacy.material.created",
                object_ref=f"pharmacy:{material_id}",
                object_version=1,
                evidence=[document_ref],
            )
            self._audit(
                connection,
                context,
                resource_id=task_id,
                event_type="pharmacy.task.created",
                object_ref=f"pharmacy:{task_id}",
                object_version=1,
                evidence=[task_number],
            )
            material_view = self._material_view(
                self._material_row(connection, scope, material_id, lock=True)
            )
            task_view = self._task_view(
                self._task_row(connection, scope, task_id, lock=True)
            )
            result = IntakeResult(task=task_view, material=material_view)
            self._remember(
                connection,
                context,
                operation="intake_material",
                key=key,
                digest=digest,
                resource_id=task_id,
                version=1,
                response=result.model_dump(mode="json"),
            )

        if self.on_task_created is not None:
            case_id = self.on_task_created(context, task_view, material_view)
            if case_id is not None and case_id.strip():
                with self.engine.begin() as connection:
                    scope = self._scope(connection, context)
                    connection.execute(
                        store.pharmacy_task.update()
                        .where(
                            store.pharmacy_task.c.environment_id == scope["environment"],
                            store.pharmacy_task.c.organization_id == scope["organization"],
                            store.pharmacy_task.c.task_id == task_id,
                        )
                        .values(case_id=case_id.strip(), updated_at=datetime.now(UTC))
                    )
                    task_view = self._task_view(
                        self._task_row(connection, scope, task_id, lock=False)
                    )
                    result = IntakeResult(task=task_view, material=material_view)
                    connection.execute(
                        store.command.update()
                        .where(
                            store.command.c.environment_id == scope["environment"],
                            store.command.c.organization_id == scope["organization"],
                            store.command.c.operation == "intake_material",
                            store.command.c.idempotency_key == key,
                        )
                        .values(response=result.model_dump(mode="json"))
                    )
        return result

    def archive_task(
        self, context: TrustedExecutionContext, task_id: str, key: str
    ) -> TaskView:
        self._require_action(context, "pharmacy_review.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"task_id": task_id, "operation": "archive_task"})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "archive_task", key, digest)
            if replay is not None:
                return TaskView.model_validate(replay)
            current = self._task_row(connection, scope, task_id, lock=True)
            allowed_from = {
                TaskStatus.COMPLETED.value,
                TaskStatus.RETURNED.value,
                TaskStatus.PAUSED.value,
                TaskStatus.PENDING_PROFESSIONAL.value,
            }
            if str(current["status"]) not in allowed_from:
                raise PharmacyFailure(
                    409, PharmacyFailureCode.CONFLICT.value, "仅已完成药师复核的任务可归档"
                )
            connection.execute(
                store.pharmacy_task.update()
                .where(
                    store.pharmacy_task.c.environment_id == scope["environment"],
                    store.pharmacy_task.c.organization_id == scope["organization"],
                    store.pharmacy_task.c.task_id == task_id,
                )
                .values(status=TaskStatus.ARCHIVED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=task_id,
                event_type="pharmacy.task.archived",
                object_ref=f"pharmacy:{task_id}",
                object_version=2,
                evidence=[str(current["task_number"])],
            )
            archived_view = self._task_view(
                self._task_row(connection, scope, task_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="archive_task",
                key=key,
                digest=digest,
                resource_id=task_id,
                version=2,
                response=archived_view.model_dump(mode="json"),
            )
        if self.on_task_archived is not None:
            self.on_task_archived(context, archived_view)
        return archived_view

    @staticmethod
    def _status_for(conclusion: ReviewConclusion, decision: ReviewDecision) -> str:
        if conclusion is ReviewConclusion.TRANSFER:
            return TaskStatus.PENDING_PROFESSIONAL.value
        if decision is ReviewDecision.CONFIRM:
            return TaskStatus.COMPLETED.value
        if decision is ReviewDecision.RETURN_FOR_SUPPLEMENT:
            return TaskStatus.RETURNED.value
        return TaskStatus.PAUSED.value

    def _name(self, context: TrustedExecutionContext) -> str:
        if self.principal_name is not None:
            name = self.principal_name(context.executor_id)
            if name is not None and name.strip():
                return name
        return str(context.executor_id)
