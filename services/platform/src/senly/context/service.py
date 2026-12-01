import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from senly.context import store
from senly.context.models import (
    CONTEXT_GRANT_STATE_LABELS,
    CONTEXT_TARGET_KIND_LABELS,
    ContextCaptureInput,
    ContextCaptureView,
    ContextDraftInput,
    ContextDraftView,
    ContextGrantCreateInput,
    ContextGrantPage,
    ContextGrantRevokeInput,
    ContextGrantState,
    ContextGrantView,
    ContextGuidanceInput,
    ContextGuidanceView,
    ContextTargetPage,
    ContextTargetView,
    DataProcessingPolicyInput,
    DataProcessingPolicyView,
    TermsDocumentView,
    VoiceSessionPage,
    VoiceSessionView,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

_GENERIC_TARGET_TOKENS = frozenset({"窗口", "应用", "页面", "网页", "系统", "桌面", "工作台"})


def _window_title_matches_target(window_title: str, target_name: str) -> bool:
    normalized_title = window_title.strip().lower()
    normalized_target = target_name.strip().lower()
    if not normalized_title or not normalized_target:
        return False
    if "heysenly" in normalized_title:
        return False
    if normalized_target in normalized_title:
        return True
    tokens = [
        token.strip().lower()
        for token in re.split(r"[·\-/|｜()（）\s]+", target_name)
        if len(token.strip()) >= 2 and token.strip().lower() not in _GENERIC_TARGET_TOKENS
    ]
    return any(token in normalized_title for token in tokens) or (
        len(normalized_title) >= 2 and normalized_title in normalized_target
    )


class ContextFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


def _utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("时间字段类型无效")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _id_list(value: Any) -> list[UUID]:
    return [UUID(str(item)) for item in value]


def _grant_view(row: Any) -> ContextGrantView:
    state = ContextGrantState(row["state"])
    return ContextGrantView(
        environment_id=UUID(row["environment_id"]),
        organization_id=UUID(row["organization_id"]),
        context_grant_id=UUID(row["context_grant_id"]),
        version=str(row["version"]),
        created_at=_utc(row["created_at"]),
        created_by=UUID(row["created_by"]),
        updated_at=_utc(row["updated_at"]),
        device_session_id=UUID(row["device_session_id"]),
        principal_id=UUID(row["principal_id"]),
        types=[str(item) for item in row["types"]],
        targets=_id_list(row["targets"]),
        purpose=row["purpose"],
        expires_at=_utc(row["expires_at"]),
        scope_ref=UUID(row["scope_ref"]),
        processing_region=row["processing_region"],
        retention_policy_id=UUID(row["retention_policy_id"]),
        state=row["state"],
        state_label=CONTEXT_GRANT_STATE_LABELS[state],
        revocation_ref=UUID(row["revocation_ref"]) if row["revocation_ref"] else None,
        capture_stopped_receipt_ref=(
            UUID(row["capture_stopped_receipt_ref"]) if row["capture_stopped_receipt_ref"] else None
        ),
        revoke_reason=row["revoke_reason"],
    )


def _policy_view(row: Any) -> DataProcessingPolicyView:
    return DataProcessingPolicyView(
        environment_id=UUID(row["environment_id"]),
        organization_id=UUID(row["organization_id"]),
        policy_id=UUID(row["policy_id"]),
        version=str(row["version"]),
        updated_at=_utc(row["updated_at"]),
        processing_region=row["processing_region"],
        provider=row["provider"],
        task_retention=row["task_retention"],
        audit_retention=row["audit_retention"],
        personal_memory=row["personal_memory"],
        export_permission=row["export_permission"],
        effective_version=row["effective_version"],
        frozen_retention=row["frozen_retention"],
        export_record=row["export_record"],
        region_policy_version=row["region_policy_version"],
    )


class Context:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        guidance_generator: Callable[..., ContextGuidanceView] | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.guidance_generator = guidance_generator
        self._capture_lock = RLock()
        self._captures: dict[tuple[str, str, str, str], ContextCaptureView] = {}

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
            raise ContextFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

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
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise ContextFailure(403, "CONTEXT_SCOPE_DENIED", "当前请求超出授权动作")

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
            raise ContextFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _grant_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        context_grant_id: UUID,
    ) -> Any:
        row = (
            connection.execute(
                select(store.context_grant).where(
                    store.context_grant.c.environment_id == scope["environment"],
                    store.context_grant.c.organization_id == scope["organization"],
                    store.context_grant.c.context_grant_id == str(context_grant_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ContextFailure(404, "CONTEXT_GRANT_UNAVAILABLE", "当前范围没有对应内容授权")
        return row

    def _processing_region(self, connection: Connection, scope: dict[str, str]) -> str:
        row = (
            connection.execute(
                select(store.data_processing_policy)
                .where(
                    store.data_processing_policy.c.environment_id == scope["environment"],
                    store.data_processing_policy.c.organization_id == scope["organization"],
                )
                .order_by(store.data_processing_policy.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return "华南一区"
        return row["processing_region"]

    def list_grants(
        self,
        context: TrustedExecutionContext,
        *,
        device_session_id: UUID | None,
        state: str | None,
        cursor: str | None,
        limit: int,
    ) -> ContextGrantPage:
        self._require_action(context, "context_grant.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.context_grant.c.environment_id == scope["environment"],
                store.context_grant.c.organization_id == scope["organization"],
                store.context_grant.c.principal_id == str(context.executor_id),
            ]
            if device_session_id is not None:
                conditions.append(store.context_grant.c.device_session_id == str(device_session_id))
            if state is not None:
                conditions.append(store.context_grant.c.state == state)
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.context_grant).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.context_grant)
                    .where(*conditions)
                    .order_by(store.context_grant.c.created_at.desc())
                    .offset(offset)
                    .limit(limit + 1)
                )
                .mappings()
                .all()
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            return ContextGrantPage(
                items=[_grant_view(row) for row in rows],
                next_cursor=str(offset + len(rows)) if has_more else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_grant(
        self,
        context: TrustedExecutionContext,
        context_grant_id: UUID,
    ) -> ContextGrantView:
        self._require_action(context, "context_grant.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._grant_row(connection, scope, context_grant_id)
            if row["principal_id"] != str(context.executor_id):
                raise ContextFailure(403, "CONTEXT_GRANT_DENIED", "当前授权不属于当前员工")
            return _grant_view(row)

    def create_grant(
        self,
        context: TrustedExecutionContext,
        body: ContextGrantCreateInput,
        key: str,
    ) -> ContextGrantView:
        self._require_action(context, "context_grant.write")
        digest = _digest({"input": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "context_grant.create", key, digest)
            if replay is not None:
                return ContextGrantView.model_validate(replay)
            if body.expires_at <= datetime.now(UTC):
                raise ContextFailure(422, "CONTEXT_GRANT_EXPIRED", "授权期限必须晚于当前时间")
            now = datetime.now(UTC)
            policy = self._policy(context)
            processing_region = self._processing_region(connection, scope)
            context_grant_id = store.new_id()
            version = 1
            connection.execute(
                store.context_grant.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    context_grant_id=str(context_grant_id),
                    version=version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    device_session_id=str(body.device_session_id),
                    principal_id=str(context.executor_id),
                    types=body.types,
                    targets=[str(item) for item in body.targets],
                    purpose=body.purpose,
                    expires_at=body.expires_at,
                    scope_ref=str(context.organization_id),
                    processing_region=processing_region,
                    retention_policy_id=str(policy.retention_policy_id),
                    state=ContextGrantState.ACTIVE.value,
                    revocation_ref=None,
                    capture_stopped_receipt_ref=None,
                    revoke_reason=None,
                )
            )
            view = _grant_view(self._grant_row(connection, scope, context_grant_id))
            self._audit(
                connection,
                context,
                resource_id=context_grant_id,
                event_type="context.grant.created",
                object_ref=f"context.context_grant:{context_grant_id}",
                object_version=version,
                evidence=[str(body.device_session_id), *[str(item) for item in body.targets]],
            )
            self._remember(
                connection,
                context,
                operation="context_grant.create",
                key=key,
                digest=digest,
                resource_id=str(context_grant_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def revoke_grant(
        self,
        context: TrustedExecutionContext,
        context_grant_id: UUID,
        body: ContextGrantRevokeInput,
        key: str,
    ) -> ContextGrantView:
        self._require_action(context, "context_grant.revoke")
        digest = _digest({"id": str(context_grant_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "context_grant.revoke", key, digest)
            if replay is not None:
                return ContextGrantView.model_validate(replay)
            row = self._grant_row(connection, scope, context_grant_id)
            if row["principal_id"] != str(context.executor_id):
                raise ContextFailure(403, "CONTEXT_GRANT_DENIED", "当前授权不属于当前员工")
            if str(row["version"]) != body.expected_version:
                raise ContextFailure(412, "CONTEXT_GRANT_VERSION_STALE", "授权版本已经变化")
            if row["state"] != ContextGrantState.ACTIVE.value:
                raise ContextFailure(409, "CONTEXT_GRANT_TERMINAL", "授权已经停止或到期")
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                store.context_grant.update()
                .where(
                    store.context_grant.c.environment_id == scope["environment"],
                    store.context_grant.c.organization_id == scope["organization"],
                    store.context_grant.c.context_grant_id == str(context_grant_id),
                )
                .values(
                    state=ContextGrantState.REVOKED.value,
                    revocation_ref=str(store.new_id()),
                    capture_stopped_receipt_ref=str(store.new_id()),
                    revoke_reason=body.reason,
                    version=version,
                    updated_at=now,
                )
            )
            view = _grant_view(self._grant_row(connection, scope, context_grant_id))
            self._audit(
                connection,
                context,
                resource_id=context_grant_id,
                event_type="context.grant.revoked",
                object_ref=f"context.context_grant:{context_grant_id}",
                object_version=version,
                evidence=[str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="context_grant.revoke",
                key=key,
                digest=digest,
                resource_id=str(context_grant_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            self._purge_grant_captures(scope, context_grant_id)
            return view

    def _purge_grant_captures(self, scope: dict[str, str], context_grant_id: UUID) -> None:
        target_grant = str(context_grant_id)
        with self._capture_lock:
            stale = [
                k
                for k, item in self._captures.items()
                if k[0] == scope["environment"]
                and k[1] == scope["organization"]
                and str(item.context_grant_id) == target_grant
            ]
            for k in stale:
                self._captures.pop(k, None)

    def _require_active_grant(
        self,
        connection: Connection,
        scope: dict[str, str],
        context: TrustedExecutionContext,
        context_grant_id: UUID,
        target_ref: UUID | None,
    ) -> Any:
        row = self._grant_row(connection, scope, context_grant_id)
        if row["principal_id"] != str(context.executor_id):
            raise ContextFailure(403, "CONTEXT_GRANT_DENIED", "当前授权不属于当前员工")
        if row["state"] != ContextGrantState.ACTIVE.value:
            self._purge_grant_captures(scope, context_grant_id)
            raise ContextFailure(403, "CONTEXT_GRANT_REVOKED", "上下文采集授权已撤销或停用")
        if _utc(row["expires_at"]) <= datetime.now(UTC):
            self._purge_grant_captures(scope, context_grant_id)
            raise ContextFailure(403, "CONTEXT_GRANT_EXPIRED", "上下文采集授权已过期")
        if target_ref is not None and str(target_ref) not in [str(item) for item in row["targets"]]:
            raise ContextFailure(403, "CONTEXT_TARGET_OUT_OF_SCOPE", "目标窗口超出授权范围")
        return row

    def register_capture(
        self,
        context: TrustedExecutionContext,
        body: ContextCaptureInput,
        key: str,
    ) -> ContextCaptureView:
        self._require_action(context, "context_grant.write")
        digest = _digest(
            {
                "capture_ref": str(body.capture_ref),
                "context_grant_id": str(body.context_grant_id),
                "target_ref": str(body.target_ref),
                "window_title": body.window_title,
            }
        )
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "context.capture.register", key, digest)
            if replay is not None:
                return ContextCaptureView.model_validate(replay)
            self._require_active_grant(
                connection, scope, context, body.context_grant_id, body.target_ref
            )
            target_name = self._target_name(connection, scope, body.target_ref)
            if target_name is None:
                raise ContextFailure(404, "CONTEXT_TARGET_UNAVAILABLE", "目标窗口未登记或不在当前范围")
            if not _window_title_matches_target(body.window_title, target_name):
                raise ContextFailure(
                    403,
                    "CONTEXT_CAPTURE_TARGET_MISMATCH",
                    "采集窗口标题与已授权目标窗口不匹配，已拒绝保存",
                )
            view = ContextCaptureView(
                capture_ref=body.capture_ref,
                context_grant_id=body.context_grant_id,
                target_ref=body.target_ref,
                window_title=body.window_title,
                image_data_url=body.image_data_url,
                width=body.width,
                height=body.height,
                captured_at=datetime.now(UTC),
            )
            cache_key = (
                scope["environment"],
                scope["organization"],
                str(context.executor_id),
                str(body.capture_ref),
            )
            with self._capture_lock:
                if len(self._captures) >= 64:
                    oldest_key = next(iter(self._captures))
                    self._captures.pop(oldest_key, None)
                self._captures[cache_key] = view
            self._audit(
                connection,
                context,
                resource_id=body.capture_ref,
                event_type="context.capture.registered",
                object_ref=f"context.capture:{body.capture_ref}",
                object_version=1,
                evidence=[str(body.context_grant_id), str(body.target_ref)],
            )
            metadata_summary = {
                "capture_ref": str(view.capture_ref),
                "context_grant_id": str(view.context_grant_id),
                "target_ref": str(view.target_ref),
                "window_title": view.window_title,
                "image_data_url": "data:image/png;base64,REDACTED",
                "width": view.width,
                "height": view.height,
                "captured_at": view.captured_at.isoformat(),
            }
            self._remember(
                connection,
                context,
                operation="context.capture.register",
                key=key,
                digest=digest,
                resource_id=str(body.capture_ref),
                version=1,
                response=metadata_summary,
            )
            return view

    def get_capture(
        self,
        context: TrustedExecutionContext,
        capture_ref: UUID,
    ) -> ContextCaptureView:
        self._require_action(context, "context_grant.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            cache_key = (
                scope["environment"],
                scope["organization"],
                str(context.executor_id),
                str(capture_ref),
            )
            with self._capture_lock:
                view = self._captures.get(cache_key)
            if view is None:
                raise ContextFailure(404, "CONTEXT_CAPTURE_UNAVAILABLE", "受控窗口截图不存在或已清理")
            self._require_active_grant(
                connection, scope, context, view.context_grant_id, view.target_ref
            )
            return view

    def generate_guidance(
        self,
        context: TrustedExecutionContext,
        body: ContextGuidanceInput,
        key: str,
    ) -> ContextGuidanceView:
        del key
        self._require_action(context, "context_grant.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._require_active_grant(
                connection, scope, context, body.context_grant_id, body.target_ref
            )
            target_name = self._target_name(connection, scope, body.target_ref)
            if target_name is None:
                raise ContextFailure(404, "CONTEXT_TARGET_UNAVAILABLE", "目标窗口未登记或不在当前范围")
            if body.window_title is not None and not _window_title_matches_target(
                body.window_title, target_name
            ):
                raise ContextFailure(
                    403,
                    "CONTEXT_CAPTURE_TARGET_MISMATCH",
                    "采集窗口标题与已授权目标窗口不匹配，已拒绝保存",
                )
        image_data_url: str | None = None
        window_title = body.window_title or target_name
        if body.capture_ref is not None:
            capture = self.get_capture(context, body.capture_ref)
            if (
                capture.context_grant_id != body.context_grant_id
                or capture.target_ref != body.target_ref
            ):
                raise ContextFailure(403, "CONTEXT_CAPTURE_SCOPE_MISMATCH", "截图与当前上下文授权不匹配")
            if not _window_title_matches_target(capture.window_title, target_name):
                raise ContextFailure(
                    403,
                    "CONTEXT_CAPTURE_TARGET_MISMATCH",
                    "采集窗口标题与已授权目标窗口不匹配，已拒绝保存",
                )
            image_data_url = capture.image_data_url
            window_title = capture.window_title
        if self.guidance_generator is None:
            raise ContextFailure(
                503,
                "GUIDANCE_MODEL_UNAVAILABLE",
                "当前环境尚未配置真实多模态指导模型通道，无法生成窗口操作指导",
            )
        view = self.guidance_generator(
            context=context,
            grant_id=body.context_grant_id,
            target_ref=body.target_ref,
            question=body.question,
            window_title=window_title,
            image_data_url=image_data_url,
            text_excerpt=body.text_excerpt,
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            self._audit(
                connection,
                context,
                resource_id=view.guidance_id,
                event_type="context.guidance.generated",
                object_ref=f"context.guidance:{view.guidance_id}",
                object_version=1,
                evidence=[str(body.context_grant_id), str(body.target_ref)],
            )
        return view

    def get_policy(self, context: TrustedExecutionContext) -> DataProcessingPolicyView:
        self._require_action(context, "context.policy.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.data_processing_policy)
                    .join(
                        store.data_processing_policy_current,
                        (
                            store.data_processing_policy.c.environment_id
                            == store.data_processing_policy_current.c.environment_id
                        )
                        & (
                            store.data_processing_policy.c.organization_id
                            == store.data_processing_policy_current.c.organization_id
                        )
                        & (
                            store.data_processing_policy.c.policy_id
                            == store.data_processing_policy_current.c.policy_id
                        )
                        & (
                            store.data_processing_policy.c.version
                            == store.data_processing_policy_current.c.version
                        ),
                    )
                    .where(
                        store.data_processing_policy.c.environment_id == scope["environment"],
                        store.data_processing_policy.c.organization_id == scope["organization"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return _default_policy(context)
            return _policy_view(row)

    def read_current_policy_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        policy_id: UUID,
        provider: str,
        region: str,
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
    ) -> DataProcessingPolicyView:
        if not connection.in_transaction():
            raise ValueError("数据处理政策读取需要当前事务")
        self._require_action(context, "context.policy.read")
        if context.resource_id != context.organization_id:
            raise ContextFailure(403, "CONTEXT_SCOPE_DENIED", "政策授权范围不一致")
        scope = self._scope(connection, context)
        authorize(connection, context, context.organization_id, "context.policy.read")
        connection.execute(
            text("SELECT context.lock_data_processing_policy(:environment,:organization,true)"),
            scope,
        )
        row = (
            connection.execute(
                select(store.data_processing_policy)
                .join(
                    store.data_processing_policy_current,
                    (
                        store.data_processing_policy.c.environment_id
                        == store.data_processing_policy_current.c.environment_id
                    )
                    & (
                        store.data_processing_policy.c.organization_id
                        == store.data_processing_policy_current.c.organization_id
                    )
                    & (
                        store.data_processing_policy.c.policy_id
                        == store.data_processing_policy_current.c.policy_id
                    )
                    & (
                        store.data_processing_policy.c.version
                        == store.data_processing_policy_current.c.version
                    ),
                )
                .where(
                    store.data_processing_policy.c.environment_id == scope["environment"],
                    store.data_processing_policy.c.organization_id == scope["organization"],
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ContextFailure(409, "CONTEXT_POLICY_UNAVAILABLE", "当前数据处理政策尚未登记")
        view = _policy_view(row)
        if (
            view.policy_id != policy_id
            or view.provider != provider
            or view.processing_region != region
        ):
            raise ContextFailure(403, "CONTEXT_POLICY_MISMATCH", "当前政策与模型配置不一致")
        return view

    def save_policy(
        self,
        context: TrustedExecutionContext,
        body: DataProcessingPolicyInput,
        key: str,
    ) -> DataProcessingPolicyView:
        self._require_action(context, "context.policy.write")
        digest = _digest({"input": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            connection.execute(
                text(
                    "SELECT context.lock_data_processing_policy(:environment,:organization,false)"
                ),
                scope,
            )
            replay = self._replay(connection, context, "context.policy.save", key, digest)
            if replay is not None:
                return DataProcessingPolicyView.model_validate(replay)
            now = datetime.now(UTC)
            policy_id = store.new_id()
            version = 1
            connection.execute(
                store.data_processing_policy.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    policy_id=str(policy_id),
                    version=version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    processing_region=body.processing_region,
                    provider=body.provider,
                    task_retention=body.task_retention,
                    audit_retention=body.audit_retention,
                    personal_memory=body.personal_memory,
                    export_permission=body.export_permission,
                    effective_version=body.effective_version,
                    frozen_retention=body.frozen_retention,
                    export_record=body.export_record,
                    region_policy_version=body.region_policy_version,
                )
            )
            current = insert(store.data_processing_policy_current).values(
                environment_id=scope["environment"],
                organization_id=scope["organization"],
                policy_id=str(policy_id),
                version=version,
            )
            connection.execute(
                current.on_conflict_do_update(
                    index_elements=["environment_id", "organization_id"],
                    set_={"policy_id": str(policy_id), "version": version},
                )
            )
            view = DataProcessingPolicyView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                policy_id=policy_id,
                version=str(version),
                updated_at=now,
                processing_region=body.processing_region,
                provider=body.provider,
                task_retention=body.task_retention,
                audit_retention=body.audit_retention,
                personal_memory=body.personal_memory,
                export_permission=body.export_permission,
                effective_version=body.effective_version,
                frozen_retention=body.frozen_retention,
                export_record=body.export_record,
                region_policy_version=body.region_policy_version,
            )
            self._audit(
                connection,
                context,
                resource_id=policy_id,
                event_type="context.policy.saved",
                object_ref=f"context.data_processing_policy:{policy_id}",
                object_version=version,
                evidence=[str(context.executor_id), body.effective_version],
            )
            self._remember(
                connection,
                context,
                operation="context.policy.save",
                key=key,
                digest=digest,
                resource_id=str(policy_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_targets(self, context: TrustedExecutionContext) -> ContextTargetPage:
        self._require_action(context, "context.target.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.context_target)
                    .where(
                        store.context_target.c.environment_id == scope["environment"],
                        store.context_target.c.organization_id == scope["organization"],
                    )
                    .order_by(store.context_target.c.target_name)
                )
                .mappings()
                .all()
            )
            return ContextTargetPage(
                items=[
                    ContextTargetView(
                        target_id=UUID(row["target_id"]),
                        target_name=row["target_name"],
                        target_kind=row["target_kind"],
                        target_kind_label=CONTEXT_TARGET_KIND_LABELS[row["target_kind"]],
                        application=row["application"],
                    )
                    for row in rows
                ],
                next_cursor=None,
                total=len(rows),
                as_of=datetime.now(UTC),
            )

    def get_terms(self, context: TrustedExecutionContext) -> TermsDocumentView:
        self._require_action(context, "context.terms.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.terms_document)
                    .where(
                        store.terms_document.c.environment_id == scope["environment"],
                        store.terms_document.c.organization_id == scope["organization"],
                    )
                    .order_by(store.terms_document.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return TermsDocumentView(
                    terms_id=store.new_id(),
                    title="服务条款与隐私说明",
                    body="待企业提供",
                    version_label="待发布",
                    effective_date="待发布",
                    updated_at=datetime.now(UTC),
                )
            return TermsDocumentView(
                terms_id=UUID(row["terms_id"]),
                title=row["title"],
                body=row["body"],
                version_label=row["version_label"],
                effective_date=row["effective_date"],
                updated_at=_utc(row["updated_at"]),
            )

    def list_voice_sessions(self, context: TrustedExecutionContext) -> VoiceSessionPage:
        self._require_action(context, "context.voice.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.voice_transcript)
                    .where(
                        store.voice_transcript.c.environment_id == scope["environment"],
                        store.voice_transcript.c.organization_id == scope["organization"],
                        store.voice_transcript.c.principal_id == str(context.executor_id),
                    )
                    .order_by(store.voice_transcript.c.created_at.desc())
                    .limit(20)
                )
                .mappings()
                .all()
            )
            return VoiceSessionPage(
                items=[
                    VoiceSessionView(
                        voice_session_id=UUID(row["voice_session_id"]),
                        transcript=row["transcript"],
                        target_name=row["target_name"],
                        key_fields=dict(row["key_fields"]),
                        created_at=_utc(row["created_at"]),
                    )
                    for row in rows
                ],
                next_cursor=None,
                total=len(rows),
                as_of=datetime.now(UTC),
            )

    def create_draft(
        self,
        context: TrustedExecutionContext,
        body: ContextDraftInput,
        key: str,
    ) -> ContextDraftView:
        self._require_action(context, "context.draft.write")
        digest = _digest({"input": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "context.draft.create", key, digest)
            if replay is not None:
                return ContextDraftView.model_validate(replay)
            if not body.verified:
                raise ContextFailure(422, "CONTEXT_DRAFT_UNVERIFIED", "需要核对目标窗口与本次用途")
            now = datetime.now(UTC)
            policy = self._policy(context)
            target_name = self._target_name(connection, scope, body.target_ref)
            processing_region = self._processing_region(connection, scope)
            context_grant_id = store.new_id()
            grant_version = 1
            connection.execute(
                store.context_grant.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    context_grant_id=str(context_grant_id),
                    version=grant_version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    device_session_id=str(body.device_session_id),
                    principal_id=str(context.executor_id),
                    types=["voice", "window"],
                    targets=[str(body.target_ref)],
                    purpose=body.purpose,
                    expires_at=now + timedelta(hours=1),
                    scope_ref=str(context.organization_id),
                    processing_region=processing_region,
                    retention_policy_id=str(policy.retention_policy_id),
                    state=ContextGrantState.ACTIVE.value,
                    revocation_ref=None,
                    capture_stopped_receipt_ref=None,
                    revoke_reason=None,
                )
            )
            draft_id = store.new_id()
            connection.execute(
                store.voice_transcript.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    voice_session_id=str(draft_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    principal_id=str(context.executor_id),
                    transcript=body.transcript,
                    target_name=target_name,
                    key_fields=body.key_fields,
                )
            )
            view = ContextDraftView(
                draft_id=draft_id,
                grant_id=context_grant_id,
                grant_version=str(grant_version),
                target_ref=body.target_ref,
                purpose=body.purpose,
                transcript=body.transcript,
                key_fields=body.key_fields,
                verified=body.verified,
                created_at=now,
            )
            self._audit(
                connection,
                context,
                resource_id=context_grant_id,
                event_type="context.draft.confirmed",
                object_ref=f"context.voice_transcript:{draft_id}",
                object_version=grant_version,
                evidence=[str(body.target_ref), str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="context.draft.create",
                key=key,
                digest=digest,
                resource_id=str(context_grant_id),
                version=grant_version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _target_name(
        self,
        connection: Connection,
        scope: dict[str, str],
        target_id: UUID,
    ) -> str | None:
        row = (
            connection.execute(
                select(store.context_target).where(
                    store.context_target.c.environment_id == scope["environment"],
                    store.context_target.c.organization_id == scope["organization"],
                    store.context_target.c.target_id == str(target_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        return row["target_name"] if row is not None else None


def _default_policy(context: TrustedExecutionContext) -> DataProcessingPolicyView:
    return DataProcessingPolicyView(
        environment_id=context.environment_id,
        organization_id=context.organization_id,
        policy_id=store.new_id(),
        version="1",
        updated_at=datetime.now(UTC),
        processing_region="华南一区",
        provider="企业统一模型网关",
        task_retention="180 天",
        audit_retention="365 天",
        personal_memory="仅本人主动保存",
        export_permission="授权岗位",
        effective_version="POLICY-v1.8",
        frozen_retention="进行中的质量处置与财务争议保留至结案后 365 天",
        export_record="下载申请、原始范围和接收岗位分别留档",
        region_policy_version="DATA-REGION-CN-SOUTH-v2.1",
    )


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
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": environment, "organization": organization},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.context_target)
            .where(
                store.context_target.c.environment_id == environment,
                store.context_target.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        targets = [
            ("WPS 表格 · 11月门店经营汇总.xlsx", "file", "WPS 表格"),
            ("ERP 门店补货 · ERP · 门店补货申请", "window", "ERP 门店补货"),
            ("剪映 · 剪映 · 门店服务介绍", "window", "剪映"),
            ("税务系统网页 · 税务业务工作台", "window", "税务系统网页"),
        ]
        for name, kind, application in targets:
            connection.execute(
                store.context_target.insert().values(
                    environment_id=environment,
                    organization_id=organization,
                    target_id=str(store.new_id()),
                    version=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                    target_name=name,
                    target_kind=kind,
                    application=application,
                )
            )
        connection.execute(
            store.terms_document.insert().values(
                environment_id=environment,
                organization_id=organization,
                terms_id=str(store.new_id()),
                version=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
                title="服务条款与隐私说明",
                body="正式服务条款与隐私文本待企业提供。",
                version_label="待发布",
                effective_date="待发布",
            )
        )
