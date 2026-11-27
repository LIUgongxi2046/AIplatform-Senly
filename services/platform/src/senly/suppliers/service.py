import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import text

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.suppliers import store
from senly.suppliers.models import (
    MaterialCreateInput,
    MaterialPage,
    MaterialView,
    ProfileCreateInput,
    ProfilePage,
    ProfileView,
    ReviewCreateInput,
    ReviewDecision,
    ReviewView,
    SubmissionContext,
    SubmissionCreateInput,
    SubmissionStatus,
    SubmissionView,
    SuppliersFailureCode,
    SupplierStatus,
)


class SuppliersFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class SuppliersService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Any | None = None,
        on_review_created: Callable[
            [TrustedExecutionContext, ProfileView, MaterialView, ReviewView], None
        ]
        | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.on_review_created = on_review_created

    @staticmethod
    def _is_expired(expiry: str) -> bool:
        raw = expiry.strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise SuppliersFailure(
                422,
                SuppliersFailureCode.INVALID.value,
                "资质有效期格式无效，应为 YYYY-MM-DD",
            )
        return date.fromisoformat(raw) < datetime.now(UTC).date()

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
            raise SuppliersFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise SuppliersFailure(
                403, SuppliersFailureCode.DENIED.value, "当前请求超出授权动作"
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
            raise SuppliersFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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
        return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)

    @staticmethod
    def _definition(body: BaseModel) -> dict[str, Any]:
        return body.model_dump(mode="json")

    def _profile_view(self, row: RowMapping) -> ProfileView:
        return ProfileView(
            supplier_id=str(row["supplier_id"]),
            supplier_name=str(row["supplier_name"]),
            archive_number=str(row["archive_number"]),
            material_count=int(row["material_count"]),
            qualification_expiry=str(row["qualification_expiry"]),
            status=str(row["status"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _material_view(self, row: RowMapping) -> MaterialView:
        return MaterialView(
            material_id=str(row["material_id"]),
            supplier_id=str(row["supplier_id"]),
            supplier_name="",
            archive_number="",
            material_type=str(row["material_type"]),
            material_version=str(row["material_version"]),
            expiry=str(row["expiry"]),
            check_result=str(row["check_result"]),
            source_location=str(row["source_location"]),
            extracted_value=str(row["extracted_value"]),
            audited_value=str(row["audited_value"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _material_view_with_supplier(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> MaterialView:
        view = self._material_view(row)
        profile = connection.execute(
            select(store.supplier_profile)
            .where(
                store.supplier_profile.c.environment_id == scope["environment"],
                store.supplier_profile.c.organization_id == scope["organization"],
                store.supplier_profile.c.supplier_id == row["supplier_id"],
            )
            .limit(1)
        ).mappings().one_or_none()
        if profile is not None:
            view.supplier_name = str(profile["supplier_name"])
            view.archive_number = str(profile["archive_number"])
        return view

    def _profile_row(
        self, connection: Connection, scope: dict[str, str], supplier_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.supplier_profile).where(
            store.supplier_profile.c.environment_id == scope["environment"],
            store.supplier_profile.c.organization_id == scope["organization"],
            store.supplier_profile.c.supplier_id == supplier_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise SuppliersFailure(
                404, SuppliersFailureCode.UNAVAILABLE.value, "当前范围没有对应供应商档案"
            )
        return row

    def _material_row(
        self, connection: Connection, scope: dict[str, str], material_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.supplier_material).where(
            store.supplier_material.c.environment_id == scope["environment"],
            store.supplier_material.c.organization_id == scope["organization"],
            store.supplier_material.c.material_id == material_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise SuppliersFailure(
                404, SuppliersFailureCode.UNAVAILABLE.value, "当前范围没有对应供应商材料"
            )
        return row

    def list_profiles(
        self,
        context: TrustedExecutionContext,
        *,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> ProfilePage:
        self._require_action(context, "supplier_profile.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.supplier_profile).where(
                store.supplier_profile.c.environment_id == scope["environment"],
                store.supplier_profile.c.organization_id == scope["organization"],
            )
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.supplier_profile.c.supplier_name.like(pattern)
                    | store.supplier_profile.c.archive_number.like(pattern)
                )
            total = len(connection.execute(statement).mappings().all())
            rows = connection.execute(
                statement.order_by(store.supplier_profile.c.supplier_name).offset(offset).limit(limit)
            ).mappings().all()
            items = [self._profile_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return ProfilePage(items=items, next_cursor=next_cursor, total=total)

    def get_profile(self, context: TrustedExecutionContext, supplier_id: str) -> ProfileView:
        self._require_action(context, "supplier_profile.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._profile_view(self._profile_row(connection, scope, supplier_id, lock=False))

    def create_profile(
        self, context: TrustedExecutionContext, body: ProfileCreateInput, key: str
    ) -> ProfileView:
        self._require_action(context, "supplier_profile.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_profile", key, digest)
            if replay is not None:
                return ProfileView.model_validate(replay)
            supplier_id = str(store.new_id())
            connection.execute(
                store.supplier_profile.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    supplier_id=supplier_id,
                    supplier_name=body.supplier_name,
                    archive_number=body.archive_number,
                    material_count=body.material_count,
                    qualification_expiry=body.qualification_expiry,
                    status=SupplierStatus.PENDING_REVIEW.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=supplier_id,
                event_type="suppliers.profile.created",
                object_ref=f"suppliers:{supplier_id}",
                object_version=1,
                evidence=[],
            )
            view = self._profile_view(self._profile_row(connection, scope, supplier_id, lock=True))
            self._remember(
                connection,
                context,
                operation="create_profile",
                key=key,
                digest=digest,
                resource_id=supplier_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_materials(
        self,
        context: TrustedExecutionContext,
        *,
        supplier_id: str,
        cursor: str | None,
        limit: int,
    ) -> MaterialPage:
        self._require_action(context, "supplier_material.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.supplier_material).where(
                store.supplier_material.c.environment_id == scope["environment"],
                store.supplier_material.c.organization_id == scope["organization"],
                store.supplier_material.c.supplier_id == supplier_id,
            )
            total = len(connection.execute(statement).mappings().all())
            rows = connection.execute(
                statement.order_by(store.supplier_material.c.material_type).offset(offset).limit(limit)
            ).mappings().all()
            items = [self._material_view_with_supplier(connection, scope, row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return MaterialPage(items=items, next_cursor=next_cursor, total=total)

    def get_material(self, context: TrustedExecutionContext, material_id: str) -> MaterialView:
        self._require_action(context, "supplier_material.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._material_view_with_supplier(
                connection, scope, self._material_row(connection, scope, material_id, lock=False)
            )

    def create_material(
        self, context: TrustedExecutionContext, body: MaterialCreateInput, key: str
    ) -> MaterialView:
        self._require_action(context, "supplier_material.create")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_material", key, digest)
            if replay is not None:
                return MaterialView.model_validate(replay)
            material_id = str(store.new_id())
            self._profile_row(connection, scope, body.supplier_id, lock=True)
            now = datetime.now(UTC)
            connection.execute(
                store.supplier_material.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    material_id=material_id,
                    supplier_id=body.supplier_id,
                    material_type=body.material_type,
                    material_version=body.material_version,
                    expiry=body.expiry,
                    check_result=body.check_result,
                    source_location=body.source_location,
                    extracted_value=body.extracted_value,
                    audited_value=body.audited_value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            connection.execute(
                store.supplier_profile.update()
                .where(
                    store.supplier_profile.c.environment_id == scope["environment"],
                    store.supplier_profile.c.organization_id == scope["organization"],
                    store.supplier_profile.c.supplier_id == body.supplier_id,
                )
                .values(status=SupplierStatus.PENDING_REVIEW.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=material_id,
                event_type="suppliers.material.created",
                object_ref=f"suppliers:{material_id}",
                object_version=1,
                evidence=[body.source_location],
            )
            view = self._material_view_with_supplier(
                connection, scope, self._material_row(connection, scope, material_id, lock=True)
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

    def _require_current_material(
        self, connection: Connection, scope: dict[str, str], material: RowMapping
    ) -> None:
        table = store.supplier_material
        current_id = connection.scalar(
            select(table.c.material_id)
            .where(
                table.c.environment_id == scope["environment"],
                table.c.organization_id == scope["organization"],
                table.c.supplier_id == material["supplier_id"],
                table.c.material_type == material["material_type"],
            )
            .order_by(table.c.created_at.desc(), table.c.material_id.desc())
            .limit(1)
        )
        if current_id != material["material_id"]:
            raise SuppliersFailure(
                409, SuppliersFailureCode.CONFLICT.value, "证照已有新版本，请读取当前材料并复核"
            )

    def _review_view(self, row: RowMapping) -> ReviewView:
        return ReviewView(
            review_id=str(row["review_id"]),
            supplier_id=str(row["supplier_id"]),
            material_id=str(row["material_id"]),
            decision=str(row["decision"]),
            basis=str(row["basis"]),
            reviewer_id=str(row["reviewer_id"]),
            reviewer_name=str(row["reviewer_name"]),
            reviewed_at=self._time(row["reviewed_at"]),
        )

    def create_review(
        self, context: TrustedExecutionContext, body: ReviewCreateInput, key: str
    ) -> ReviewView:
        self._require_action(context, "supplier_review.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        profile_view: ProfileView | None = None
        material_view: MaterialView | None = None
        created_view: ReviewView | None = None
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_review", key, digest)
            if replay is not None:
                return ReviewView.model_validate(replay)
            material = self._material_row(connection, scope, body.material_id, lock=False)
            supplier_id = str(material["supplier_id"])
            self._profile_row(connection, scope, supplier_id, lock=True)
            self._require_current_material(connection, scope, material)
            if (
                body.decision is ReviewDecision.CONFIRM
                and self._is_expired(str(material["expiry"]))
            ):
                raise SuppliersFailure(
                    409,
                    SuppliersFailureCode.EXPIRED.value,
                    "当前供应商证照已过期，不能确认为有效",
                )
            review_id = str(store.new_id())
            connection.execute(
                store.supplier_review.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    review_id=review_id,
                    supplier_id=supplier_id,
                    material_id=body.material_id,
                    decision=body.decision.value,
                    basis=body.basis,
                    reviewer_id=str(context.executor_id),
                    reviewer_name=self._name(context),
                    reviewed_at=now,
                )
            )
            next_status = (
                SupplierStatus.VERIFIED.value
                if body.decision is ReviewDecision.CONFIRM
                else SupplierStatus.PENDING_REVIEW.value
            )
            connection.execute(
                store.supplier_profile.update()
                .where(
                    store.supplier_profile.c.supplier_id == supplier_id,
                    store.supplier_profile.c.environment_id == scope["environment"],
                    store.supplier_profile.c.organization_id == scope["organization"],
                )
                .values(status=next_status, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=review_id,
                event_type="suppliers.review.created",
                object_ref=f"suppliers:{review_id}",
                object_version=1,
                evidence=[body.basis],
            )
            created_view = ReviewView(
                review_id=review_id,
                supplier_id=supplier_id,
                material_id=body.material_id,
                decision=body.decision.value,
                basis=body.basis,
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
                response=created_view.model_dump(mode="json"),
            )
            profile_view = self._profile_view(
                self._profile_row(connection, scope, supplier_id, lock=False)
            )
            material_view = self._material_view_with_supplier(connection, scope, material)
        if (
            self.on_review_created is not None
            and profile_view is not None
            and material_view is not None
            and created_view is not None
        ):
            self.on_review_created(context, profile_view, material_view, created_view)
        return created_view

    def get_submission_context(
        self, context: TrustedExecutionContext, supplier_id: str, material_id: str
    ) -> SubmissionContext:
        self._require_action(context, "supplier_submission.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            profile = self._profile_view(
                self._profile_row(connection, scope, supplier_id, lock=False)
            )
            material = self._material_view_with_supplier(
                connection, scope, self._material_row(connection, scope, material_id, lock=False)
            )
            if material.supplier_id != supplier_id:
                raise SuppliersFailure(
                    404, SuppliersFailureCode.UNAVAILABLE.value, "当前供应商没有对应材料"
                )
            review_row = (
                connection.execute(
                    select(store.supplier_review)
                    .where(
                        store.supplier_review.c.environment_id == scope["environment"],
                        store.supplier_review.c.organization_id == scope["organization"],
                        store.supplier_review.c.material_id == material_id,
                    )
                    .order_by(store.supplier_review.c.reviewed_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            review = None if review_row is None else self._review_view(review_row)
            submission_row = (
                connection.execute(
                    select(store.supplier_submission)
                    .where(
                        store.supplier_submission.c.environment_id == scope["environment"],
                        store.supplier_submission.c.organization_id == scope["organization"],
                        store.supplier_submission.c.material_id == material_id,
                    )
                    .order_by(store.supplier_submission.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            submission = (
                None
                if submission_row is None
                else self._submission_view(
                    submission_row,
                    supplier_name=profile.supplier_name,
                    material_version=material.material_version,
                )
            )
            return SubmissionContext(
                profile=profile, material=material, review=review, submission=submission
            )

    def _submission_view(
        self,
        row: RowMapping,
        *,
        supplier_name: str = "",
        material_version: str = "",
    ) -> SubmissionView:
        return SubmissionView(
            submission_id=str(row["submission_id"]),
            supplier_id=str(row["supplier_id"]),
            supplier_name=supplier_name,
            material_id=str(row["material_id"]),
            material_version=material_version,
            confirmant_name=str(row["confirmant_name"]),
            conclusion=str(row["conclusion"]),
            original_application=str(row["original_application"]),
            request_number=str(row["request_number"]),
            scope=str(row["scope"]),
            condition=str(row["condition"]),
            status=str(row["status"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def get_submission(
        self, context: TrustedExecutionContext, submission_id: str
    ) -> SubmissionView:
        self._require_action(context, "supplier_submission.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.supplier_submission).where(
                        store.supplier_submission.c.environment_id == scope["environment"],
                        store.supplier_submission.c.organization_id == scope["organization"],
                        store.supplier_submission.c.submission_id == submission_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise SuppliersFailure(
                    404, SuppliersFailureCode.UNAVAILABLE.value, "当前范围没有对应采购提交记录"
                )
            profile = self._profile_row(connection, scope, str(row["supplier_id"]), lock=False)
            material = self._material_row(connection, scope, str(row["material_id"]), lock=False)
            return self._submission_view(
                row,
                supplier_name=str(profile["supplier_name"]),
                material_version=str(material["material_version"]),
            )

    def create_submission(
        self, context: TrustedExecutionContext, body: SubmissionCreateInput, key: str
    ) -> SubmissionView:
        self._require_action(context, "supplier_submission.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_submission", key, digest)
            if replay is not None:
                return SubmissionView.model_validate(replay)
            profile = self._profile_row(connection, scope, body.supplier_id, lock=True)
            material = self._material_row(connection, scope, body.material_id, lock=False)
            if str(material["supplier_id"]) != body.supplier_id:
                raise SuppliersFailure(
                    404, SuppliersFailureCode.UNAVAILABLE.value, "当前供应商没有对应材料"
                )
            self._require_current_material(connection, scope, material)
            if self._is_expired(str(material["expiry"])):
                raise SuppliersFailure(
                    409,
                    SuppliersFailureCode.EXPIRED.value,
                    "当前供应商证照已过期，不能提交原系统",
                )
            review_row = (
                connection.execute(
                    select(store.supplier_review)
                    .where(
                        store.supplier_review.c.environment_id == scope["environment"],
                        store.supplier_review.c.organization_id == scope["organization"],
                        store.supplier_review.c.material_id == body.material_id,
                    )
                    .order_by(store.supplier_review.c.reviewed_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if review_row is None or str(review_row["decision"]) != ReviewDecision.CONFIRM.value:
                raise SuppliersFailure(
                    409,
                    SuppliersFailureCode.CONFLICT.value,
                    "当前材料尚未确认，不能提交原系统",
                )
            submission_id = str(store.new_id())
            original_application = f"SRM-{now:%y%m%d}-{int(now.timestamp()) % 100000:05d}"
            request_number = f"REQ-{original_application}"
            connection.execute(
                store.supplier_submission.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    submission_id=submission_id,
                    supplier_id=body.supplier_id,
                    material_id=body.material_id,
                    confirmant_name=self._name(context),
                    conclusion="资料完整，有效期内",
                    original_application=original_application,
                    request_number=request_number,
                    scope=body.scope,
                    condition=body.condition,
                    status=SubmissionStatus.SUBMITTED.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=submission_id,
                event_type="suppliers.submission.created",
                object_ref=f"suppliers:{submission_id}",
                object_version=1,
                evidence=[body.scope, body.condition],
            )
            view = SubmissionView(
                submission_id=submission_id,
                supplier_id=body.supplier_id,
                supplier_name=str(profile["supplier_name"]),
                material_id=body.material_id,
                material_version=str(material["material_version"]),
                confirmant_name=self._name(context),
                conclusion="资料完整，有效期内",
                original_application=original_application,
                request_number=request_number,
                scope=body.scope,
                condition=body.condition,
                status=SubmissionStatus.SUBMITTED.value,
                created_at=now,
                updated_at=now,
            )
            self._remember(
                connection,
                context,
                operation="create_submission",
                key=key,
                digest=digest,
                resource_id=submission_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def _name(self, context: TrustedExecutionContext) -> str:
        if self.principal_name is not None:
            name = self.principal_name(context.executor_id)
            if name is not None and name.strip():
                return name
        return str(context.executor_id)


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
                .select_from(store.supplier_profile)
                .where(
                    store.supplier_profile.c.environment_id == environment,
                    store.supplier_profile.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if existing > 0:
            return
        suppliers = [
            (
                "华南医药供应有限公司",
                "SUP-00246",
                12,
                "2027-06-30",
                "经营资质",
                "v2.3",
                "一致",
                "经营资质.pdf 第 2 页",
                "2027-06-30",
                "2027-06-30",
            ),
            (
                "粤康医疗用品有限公司",
                "SUP-00247",
                8,
                "2027-09-15",
                "医疗器械经营备案",
                "v1.5",
                "一致",
                "医疗器械经营备案.pdf 第 1 页",
                "2027-09-15",
                "2027-09-15",
            ),
            (
                "岭南康源医药有限公司",
                "SUP-00248",
                10,
                "2025-12-31",
                "药品经营许可证",
                "v1.1",
                "证件已过期",
                "药品经营许可证.pdf 第 3 页",
                "2025-12-31",
                "2025-12-31",
            ),
        ]
        for (
            name,
            archive_number,
            material_count,
            expiry,
            material_type,
            material_version,
            check_result,
            source_location,
            extracted_value,
            audited_value,
        ) in suppliers:
            supplier_id = str(store.new_id())
            material_id = str(store.new_id())
            connection.execute(
                store.supplier_profile.insert().values(
                    **scope,
                    supplier_id=supplier_id,
                    supplier_name=name,
                    archive_number=archive_number,
                    material_count=material_count,
                    qualification_expiry=expiry,
                    status=SupplierStatus.PENDING_REVIEW.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
            connection.execute(
                store.supplier_material.insert().values(
                    **scope,
                    material_id=material_id,
                    supplier_id=supplier_id,
                    material_type=material_type,
                    material_version=material_version,
                    expiry=expiry,
                    check_result=check_result,
                    source_location=source_location,
                    extracted_value=extracted_value,
                    audited_value=audited_value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
