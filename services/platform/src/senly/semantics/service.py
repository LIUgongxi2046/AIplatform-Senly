from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import text

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.semantics import store
from senly.semantics.models import (
    MAPPING_STATUS_LABELS,
    METRIC_STATUS_LABELS,
    DirectoryItemView,
    DirectoryPage,
    DisableInput,
    MappingCreateInput,
    MappingPage,
    MappingStatus,
    MappingView,
    MetricCreateInput,
    MetricPage,
    MetricStatus,
    MetricView,
    PublishInput,
    SemanticsFailureCode,
)


class SemanticsFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class SemanticsService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Any | None = None,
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
            raise SemanticsFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise SemanticsFailure(
                403, SemanticsFailureCode.DENIED.value, "当前请求超出授权动作"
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
        lock = f"semantics:command:{context.environment_id}:{context.organization_id}:{operation}:{key}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock, 0))))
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
            raise SemanticsFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    def _metric_view(self, row: RowMapping) -> MetricView:
        status = MetricStatus(str(row["status"]))
        return MetricView(
            metric_id=str(row["metric_id"]),
            version=str(row["version"]),
            name=str(row["name"]),
            identifier=str(row["identifier"]),
            formula=str(row["formula"]),
            dimensions=str(row["dimensions"]),
            unit=str(row["unit"]),
            currency=str(row["currency"]),
            time_boundary=str(row["time_boundary"]),
            timezone=str(row["timezone"]),
            owner_id=str(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            source_ref=str(row["source_ref"]),
            source_version=str(row["source_version"]),
            calculation_scope=str(row["calculation_scope"]),
            status=status.value,
            status_label=METRIC_STATUS_LABELS[status],
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _mapping_view(self, row: RowMapping) -> MappingView:
        status = MappingStatus(str(row["status"]))
        return MappingView(
            mapping_id=str(row["mapping_id"]),
            version=str(row["version"]),
            name=str(row["name"]),
            identifier=str(row["identifier"]),
            source_id=str(row["source_id"]),
            unified_id=str(row["unified_id"]),
            unit_rule=str(row["unit_rule"]),
            constraint_text=str(row["constraint_text"]),
            valid_from=self._time(row["valid_from"]),
            valid_until=None if row["valid_until"] is None else self._time(row["valid_until"]),
            source_ref=str(row["source_ref"]),
            source_version=str(row["source_version"]),
            status=status.value,
            status_label=MAPPING_STATUS_LABELS[status],
            owner_id=str(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def list_directory(
        self,
        context: TrustedExecutionContext,
        *,
        query: str | None,
        kind: str | None,
        cursor: str | None,
        limit: int,
    ) -> DirectoryPage:
        self._require_action(context, "metric.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            items: list[DirectoryItemView] = []
            metric_statement = select(store.metric_definition).where(
                store.metric_definition.c.environment_id == scope["environment"],
                store.metric_definition.c.organization_id == scope["organization"],
            )
            mapping_statement = select(store.object_mapping).where(
                store.object_mapping.c.environment_id == scope["environment"],
                store.object_mapping.c.organization_id == scope["organization"],
            )
            if query:
                pattern = f"%{query}%"
                metric_statement = metric_statement.where(
                    store.metric_definition.c.name.like(pattern)
                    | store.metric_definition.c.identifier.like(pattern)
                )
                mapping_statement = mapping_statement.where(
                    store.object_mapping.c.name.like(pattern)
                    | store.object_mapping.c.identifier.like(pattern)
                )
            if kind is not None:
                if kind == "metric":
                    mapping_statement = mapping_statement.where(
                        store.object_mapping.c.mapping_id == ""
                    )
                elif kind == "object":
                    metric_statement = metric_statement.where(
                        store.metric_definition.c.metric_id == ""
                    )
            metric_rows = connection.execute(
                metric_statement.order_by(store.metric_definition.c.name)
            ).mappings().all()
            mapping_rows = connection.execute(
                mapping_statement.order_by(store.object_mapping.c.name)
            ).mappings().all()
            for row in metric_rows:
                view = self._metric_view(row)
                items.append(
                    DirectoryItemView(
                        ref=view.metric_id,
                        kind="metric",
                        kind_label="指标",
                        name=view.name,
                        identifier=view.identifier,
                        unit=view.unit,
                        constraint_text=view.calculation_scope,
                        source_version=view.source_version,
                        owner_name=view.owner_name,
                        version=view.version,
                        status=view.status,
                        status_label=view.status_label,
                    )
                )
            for row in mapping_rows:
                view = self._mapping_view(row)
                items.append(
                    DirectoryItemView(
                        ref=view.mapping_id,
                        kind="object",
                        kind_label="对象",
                        name=view.name,
                        identifier=view.identifier,
                        unit=view.unit_rule,
                        constraint_text=view.constraint_text,
                        source_version=view.source_version,
                        owner_name=view.owner_name,
                        version=view.version,
                        status=view.status,
                        status_label=view.status_label,
                    )
                )
            total = len(items)
            window = items[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return DirectoryPage(items=window, next_cursor=next_cursor, total=total)

    def list_metrics(
        self,
        context: TrustedExecutionContext,
        *,
        status: MetricStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> MetricPage:
        self._require_action(context, "metric.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.metric_definition).where(
                store.metric_definition.c.environment_id == scope["environment"],
                store.metric_definition.c.organization_id == scope["organization"],
            )
            if status is not None:
                statement = statement.where(store.metric_definition.c.status == status.value)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.metric_definition.c.name.like(pattern)
                    | store.metric_definition.c.identifier.like(pattern)
                )
            total = len(connection.execute(statement).mappings().all())
            rows = connection.execute(
                statement.order_by(store.metric_definition.c.name).offset(offset).limit(limit)
            ).mappings().all()
            items = [self._metric_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return MetricPage(items=items, next_cursor=next_cursor, total=total)

    def _metric_row(
        self, connection: Connection, scope: dict[str, str], metric_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.metric_definition).where(
            store.metric_definition.c.environment_id == scope["environment"],
            store.metric_definition.c.organization_id == scope["organization"],
            store.metric_definition.c.metric_id == metric_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise SemanticsFailure(
                404, SemanticsFailureCode.UNAVAILABLE.value, "当前范围没有对应指标定义"
            )
        return row

    def get_metric(self, context: TrustedExecutionContext, metric_id: str) -> MetricView:
        self._require_action(context, "metric.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._metric_view(self._metric_row(connection, scope, metric_id, lock=False))

    def read_published_metrics(
        self, context: TrustedExecutionContext, identifiers: tuple[str, ...]
    ) -> dict[str, MetricView]:
        self._require_action(context, "metric.read")
        metric = store.metric_definition
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = connection.execute(
                select(metric).where(
                    metric.c.environment_id == scope["environment"],
                    metric.c.organization_id == scope["organization"],
                    metric.c.identifier.in_(identifiers),
                    metric.c.status == MetricStatus.PUBLISHED.value,
                )
            ).mappings().all()
        result = {str(row["identifier"]): self._metric_view(row) for row in rows}
        if len(result) != len(rows):
            raise SemanticsFailure(409, SemanticsFailureCode.CONFLICT.value, "指标生效定义不唯一")
        return result

    def _lock_metric_identifier(
        self, connection: Connection, scope: dict[str, str], identifier: str
    ) -> None:
        lock = f"semantics:metric:{scope['environment']}:{scope['organization']}:{identifier}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock, 0))))

    def create_metric(
        self, context: TrustedExecutionContext, body: MetricCreateInput, key: str,
        *, previous_id: str | None = None, expected_version: str | None = None,
    ) -> MetricView:
        action = "metric.create" if previous_id is None else "metric.update_draft"
        operation = "create_metric" if previous_id is None else "revise_metric"
        self._require_action(context, action)
        now = datetime.now(UTC)
        command: dict[str, Any] = {"body": body.model_dump(mode="json")}
        if previous_id is not None:
            command.update(previous_id=previous_id, expected_version=expected_version,
                           actor=str(context.executor_id))
        digest = parameter_digest(command)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, operation, key, digest)
            if replay is not None:
                return MetricView.model_validate(replay)
            self._lock_metric_identifier(connection, scope, body.identifier)
            metric = store.metric_definition
            existing = connection.execute(select(metric).where(
                metric.c.environment_id == scope["environment"],
                metric.c.organization_id == scope["organization"],
                metric.c.identifier == body.identifier,
            ).order_by(metric.c.version.desc(), metric.c.created_at.desc())).mappings().all()
            version = 1
            if previous_id is None and existing:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.IDENTIFIER_CONFLICT.value, "指标标识已经存在"
                )
            if previous_id is not None:
                previous = self._metric_row(connection, scope, previous_id, lock=True)
                if (
                    not existing or str(existing[0]["metric_id"]) != previous_id
                    or str(previous["version"]) != expected_version
                    or previous["status"] == MetricStatus.DRAFT.value
                ):
                    raise SemanticsFailure(
                        409, SemanticsFailureCode.CONFLICT.value, "指标修订需要引用该标识的当前有效版本"
                    )
                version = int(previous["version"]) + 1
            metric_id = str(store.new_id())
            connection.execute(
                store.metric_definition.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    metric_id=metric_id,
                    version=version,
                    name=body.name,
                    identifier=body.identifier,
                    formula=body.formula,
                    dimensions=body.dimensions,
                    unit=body.unit,
                    currency=body.currency,
                    time_boundary=body.time_boundary,
                    timezone=body.timezone,
                    owner_id=body.owner_id,
                    owner_name=body.owner_name,
                    source_ref=body.source_ref,
                    source_version=body.source_version,
                    calculation_scope=body.calculation_scope,
                    status=MetricStatus.DRAFT.value,
                    definition=self._definition(body),
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=metric_id,
                event_type="semantics.metric.created" if previous_id is None else "semantics.metric.revised",
                object_ref=f"semantics:{metric_id}",
                object_version=version,
                evidence=[body.source_ref] if previous_id is None else [body.source_ref, previous_id],
            )
            view = self._metric_view(
                self._metric_row(connection, scope, metric_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation=operation,
                key=key,
                digest=digest,
                resource_id=metric_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def patch_metric(
        self,
        context: TrustedExecutionContext,
        metric_id: str,
        body: MetricCreateInput,
        expected_version: str,
    ) -> MetricView:
        self._require_action(context, "metric.update_draft")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._metric_row(connection, scope, metric_id, lock=True)
            if str(row["version"]) != expected_version:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.CONFLICT.value, "指标定义版本已经变化"
                )
            if MetricStatus(str(row["status"])) is not MetricStatus.DRAFT:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.CONFLICT.value, "仅草稿指标可以修改"
                )
            if body.identifier != row["identifier"]:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.IDENTIFIER_CONFLICT.value, "已登记的指标标识不能改用其他标识"
                )
            connection.execute(
                store.metric_definition.update()
                .where(
                    store.metric_definition.c.metric_id == metric_id,
                    store.metric_definition.c.environment_id == scope["environment"],
                    store.metric_definition.c.organization_id == scope["organization"],
                )
                .values(
                    name=body.name,
                    formula=body.formula,
                    dimensions=body.dimensions,
                    unit=body.unit,
                    currency=body.currency,
                    time_boundary=body.time_boundary,
                    timezone=body.timezone,
                    owner_id=body.owner_id,
                    owner_name=body.owner_name,
                    source_ref=body.source_ref,
                    source_version=body.source_version,
                    calculation_scope=body.calculation_scope,
                    definition=self._definition(body),
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=metric_id,
                event_type="semantics.metric.updated",
                object_ref=f"semantics:{metric_id}",
                object_version=int(row["version"]) + 1,
                evidence=[body.source_ref],
            )
            connection.execute(
                text(
                    "UPDATE semantics.metric_definition SET version=version+1 "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND metric_id=:metric"
                ),
                {
                    "environment": scope["environment"],
                    "organization": scope["organization"],
                    "metric": metric_id,
                },
            )
            return self._metric_view(
                self._metric_row(connection, scope, metric_id, lock=True)
            )

    def publish_metric(
        self, context: TrustedExecutionContext, metric_id: str, body: PublishInput, key: str
    ) -> MetricView:
        self._require_action(context, "metric.publish")
        digest = parameter_digest({"body": body.model_dump(mode="json"), "metric_id": metric_id})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "publish_metric", key, digest)
            if replay is not None:
                return MetricView.model_validate(replay)
            target = self._metric_row(connection, scope, metric_id, lock=False)
            self._lock_metric_identifier(connection, scope, str(target["identifier"]))
            row = self._metric_row(connection, scope, metric_id, lock=True)
            if MetricStatus(str(row["status"])) is MetricStatus.DISABLED:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.CONFLICT.value, "已停用指标不能发布"
                )
            metric = store.metric_definition
            previous = connection.scalars(metric.update().where(
                metric.c.environment_id == scope["environment"],
                metric.c.organization_id == scope["organization"],
                metric.c.identifier == row["identifier"],
                metric.c.metric_id != metric_id,
                metric.c.status == MetricStatus.PUBLISHED.value,
            ).values(status=MetricStatus.DISABLED.value, updated_at=now).returning(metric.c.metric_id)).all()
            connection.execute(
                store.metric_definition.update()
                .where(
                    store.metric_definition.c.metric_id == metric_id,
                    store.metric_definition.c.environment_id == scope["environment"],
                    store.metric_definition.c.organization_id == scope["organization"],
                )
                .values(status=MetricStatus.PUBLISHED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=metric_id,
                event_type="semantics.metric.published",
                object_ref=f"semantics:{metric_id}",
                object_version=int(row["version"]),
                evidence=[body.reason, *(str(reference) for reference in previous)],
            )
            view = self._metric_view(
                self._metric_row(connection, scope, metric_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="publish_metric",
                key=key,
                digest=digest,
                resource_id=metric_id,
                version=int(row["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def disable_metric(
        self, context: TrustedExecutionContext, metric_id: str, body: DisableInput, key: str
    ) -> MetricView:
        self._require_action(context, "metric.disable")
        digest = parameter_digest({"body": body.model_dump(mode="json"), "metric_id": metric_id})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "disable_metric", key, digest)
            if replay is not None:
                return MetricView.model_validate(replay)
            row = self._metric_row(connection, scope, metric_id, lock=True)
            connection.execute(
                store.metric_definition.update()
                .where(
                    store.metric_definition.c.metric_id == metric_id,
                    store.metric_definition.c.environment_id == scope["environment"],
                    store.metric_definition.c.organization_id == scope["organization"],
                )
                .values(status=MetricStatus.DISABLED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=metric_id,
                event_type="semantics.metric.disabled",
                object_ref=f"semantics:{metric_id}",
                object_version=int(row["version"]),
                evidence=[body.reason, body.impact_snapshot],
            )
            view = self._metric_view(
                self._metric_row(connection, scope, metric_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="disable_metric",
                key=key,
                digest=digest,
                resource_id=metric_id,
                version=int(row["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def list_mappings(
        self,
        context: TrustedExecutionContext,
        *,
        status: MappingStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> MappingPage:
        self._require_action(context, "object_mapping.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.object_mapping).where(
                store.object_mapping.c.environment_id == scope["environment"],
                store.object_mapping.c.organization_id == scope["organization"],
            )
            if status is not None:
                statement = statement.where(store.object_mapping.c.status == status.value)
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.object_mapping.c.name.like(pattern)
                    | store.object_mapping.c.identifier.like(pattern)
                )
            total = len(connection.execute(statement).mappings().all())
            rows = connection.execute(
                statement.order_by(store.object_mapping.c.name).offset(offset).limit(limit)
            ).mappings().all()
            items = [self._mapping_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return MappingPage(items=items, next_cursor=next_cursor, total=total)

    def _mapping_row(
        self, connection: Connection, scope: dict[str, str], mapping_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.object_mapping).where(
            store.object_mapping.c.environment_id == scope["environment"],
            store.object_mapping.c.organization_id == scope["organization"],
            store.object_mapping.c.mapping_id == mapping_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise SemanticsFailure(
                404, SemanticsFailureCode.UNAVAILABLE.value, "当前范围没有对应对象映射"
            )
        return row

    def get_mapping(self, context: TrustedExecutionContext, mapping_id: str) -> MappingView:
        self._require_action(context, "object_mapping.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._mapping_view(self._mapping_row(connection, scope, mapping_id, lock=False))

    def create_mapping(
        self, context: TrustedExecutionContext, body: MappingCreateInput, key: str
    ) -> MappingView:
        self._require_action(context, "object_mapping.create")
        now = datetime.now(UTC)
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_mapping", key, digest)
            if replay is not None:
                return MappingView.model_validate(replay)
            if body.valid_until is not None and body.valid_until <= body.valid_from:
                raise SemanticsFailure(
                    422, SemanticsFailureCode.INVALID.value, "生效区间无效"
                )
            existing = (
                connection.execute(
                    select(store.object_mapping).where(
                        store.object_mapping.c.environment_id == scope["environment"],
                        store.object_mapping.c.organization_id == scope["organization"],
                        store.object_mapping.c.identifier == body.identifier,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                raise SemanticsFailure(
                    409, SemanticsFailureCode.IDENTIFIER_CONFLICT.value, "对象映射标识已经存在"
                )
            mapping_id = str(store.new_id())
            connection.execute(
                store.object_mapping.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    mapping_id=mapping_id,
                    version=1,
                    name=body.name,
                    identifier=body.identifier,
                    source_id=body.source_id,
                    unified_id=body.unified_id,
                    unit_rule=body.unit_rule,
                    constraint_text=body.constraint_text,
                    valid_from=body.valid_from,
                    valid_until=body.valid_until,
                    source_ref=body.source_ref,
                    source_version=body.source_version,
                    status=MappingStatus.PENDING_VERIFICATION.value,
                    owner_id=body.owner_id,
                    owner_name=body.owner_name,
                    definition=self._definition(body),
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=mapping_id,
                event_type="semantics.mapping.created",
                object_ref=f"semantics:{mapping_id}",
                object_version=1,
                evidence=[body.source_ref],
            )
            view = self._mapping_view(
                self._mapping_row(connection, scope, mapping_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="create_mapping",
                key=key,
                digest=digest,
                resource_id=mapping_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view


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
        existing = set(connection.scalars(
            select(store.metric_definition.c.identifier)
            .where(
                store.metric_definition.c.environment_id == env,
                store.metric_definition.c.organization_id == org,
            )
        ))
        if not {"net_sales", "gross_margin_rate", "inventory_turnover_days", "orders",
                "average_order_value", "gross_margin"}.issubset(existing):
            metrics = [
                {
                    "metric_id": str(
                        uuid5(organization_id, "SIMULATED:semantics:metric:net_sales")
                    ),
                    "name": "净销售额",
                    "identifier": "net_sales",
                    "formula": "销售实收金额 - 已完成退款金额",
                    "dimensions": "组织、门店、日期",
                    "unit": "元",
                    "currency": "CNY",
                    "time_boundary": "自然日 00:00:00 至 23:59:59",
                    "timezone": "Asia/Shanghai",
                    "source_ref": "SRC-SALES",
                    "source_version": "erp-sales-v1.6",
                    "calculation_scope": "全集团已日结直营及加盟门店",
                },
                {
                    "metric_id": str(
                        uuid5(organization_id, "SIMULATED:semantics:metric:gross_margin_rate")
                    ),
                    "name": "毛利率",
                    "identifier": "gross_margin_rate",
                    "formula": "(净销售额 - 销售成本) / 净销售额 * 100%",
                    "dimensions": "组织、门店、品类、日期",
                    "unit": "%",
                    "currency": "CNY",
                    "time_boundary": "自然日 00:00:00 至 23:59:59",
                    "timezone": "Asia/Shanghai",
                    "source_ref": "SRC-SALES",
                    "source_version": "erp-sales-v1.6",
                    "calculation_scope": "已核算含税成本的零售订单",
                },
                {
                    "metric_id": str(
                        uuid5(
                            organization_id,
                            "SIMULATED:semantics:metric:inventory_turnover_days",
                        )
                    ),
                    "name": "库存周转天数",
                    "identifier": "inventory_turnover_days",
                    "formula": "期末可用库存金额 / 近7天日均销售成本",
                    "dimensions": "仓库、门店、SKU",
                    "unit": "天",
                    "currency": "CNY",
                    "time_boundary": "每日日末库存快照",
                    "timezone": "Asia/Shanghai",
                    "source_ref": "SRC-INV",
                    "source_version": "erp-inv-v1.4",
                    "calculation_scope": "在库有效批次药品及健康品",
                },
            ]
            for identifier, name, formula, unit in (
                ("orders", "成交订单", "已完成支付且未全额退款的订单数", "笔"),
                ("average_order_value", "客单价", "净销售额 ÷ 成交订单数", "元"),
                ("gross_margin", "毛利率", "(净销售额 − 销售成本) ÷ 净销售额", "%"),
            ):
                metrics.append({
                    **metrics[0],
                    "metric_id": str(uuid5(organization_id, f"SIMULATED:semantics:metric:{identifier}")),
                    "identifier": identifier,
                    "name": name,
                    "formula": formula,
                    "unit": unit,
                })
            for m in metrics:
                if m["identifier"] in existing:
                    continue
                definition = {
                    "name": m["name"],
                    "identifier": m["identifier"],
                    "formula": m["formula"],
                    "dimensions": m["dimensions"],
                    "unit": m["unit"],
                    "currency": m["currency"],
                    "time_boundary": m["time_boundary"],
                    "timezone": m["timezone"],
                    "owner_id": str(actor_id),
                    "owner_name": "SIMULATED数据负责人",
                    "source_ref": m["source_ref"],
                    "source_version": m["source_version"],
                    "calculation_scope": m["calculation_scope"],
                }
                connection.execute(
                    store.metric_definition.insert().values(
                        environment_id=env,
                        organization_id=org,
                        metric_id=m["metric_id"],
                        version=1,
                        name=m["name"],
                        identifier=m["identifier"],
                        formula=m["formula"],
                        dimensions=m["dimensions"],
                        unit=m["unit"],
                        currency=m["currency"],
                        time_boundary=m["time_boundary"],
                        timezone=m["timezone"],
                        owner_id=str(actor_id),
                        owner_name="SIMULATED数据负责人",
                        source_ref=m["source_ref"],
                        source_version=m["source_version"],
                        calculation_scope=m["calculation_scope"],
                        status=MetricStatus.PUBLISHED.value,
                        definition=definition,
                        created_at=now,
                        updated_at=now,
                        created_by=str(actor_id),
                    )
                )

        existing_map = connection.execute(
            select(func.count())
            .select_from(store.object_mapping)
            .where(
                store.object_mapping.c.environment_id == env,
                store.object_mapping.c.organization_id == org,
            )
        ).scalar_one()
        if int(existing_map) == 0:
            mapping_id = str(uuid5(organization_id, "SIMULATED:semantics:mapping:store_sales"))
            mapping_def = {
                "name": "门店日结与库存对象映射",
                "identifier": "store_daily_inventory_map",
                "source_id": "ERP.pos_daily_settlement",
                "unified_id": "ontology.inventory_exception",
                "unit_rule": "盒 / 元统一口径换算",
                "constraint_text": "须核对门店主数据编码与批次单位一致",
                "valid_from": now.isoformat(),
                "valid_until": None,
                "source_ref": "SRC-SALES",
                "source_version": "map-2026.11",
                "owner_id": str(actor_id),
                "owner_name": "SIMULATED数据负责人",
            }
            connection.execute(
                store.object_mapping.insert().values(
                    environment_id=env,
                    organization_id=org,
                    mapping_id=mapping_id,
                    version=1,
                    name="门店日结与库存对象映射",
                    identifier="store_daily_inventory_map",
                    source_id="ERP.pos_daily_settlement",
                    unified_id="ontology.inventory_exception",
                    unit_rule="盒 / 元统一口径换算",
                    constraint_text="须核对门店主数据编码与批次单位一致",
                    valid_from=now,
                    valid_until=None,
                    source_ref="SRC-SALES",
                    source_version="map-2026.11",
                    status=MappingStatus.PUBLISHED.value,
                    owner_id=str(actor_id),
                    owner_name="SIMULATED数据负责人",
                    definition=mapping_def,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
