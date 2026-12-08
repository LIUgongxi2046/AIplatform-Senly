from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.data_models import (
    DataProductDefinition,
    DataProductPage,
    DataProductView,
    DataQualityState,
    DataResourceStatus,
    DataSyncInput,
    DataSyncMode,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.data import store
from senly.data.models import (
    BATCH_LABELS,
    KIND_LABELS,
    RECOVERY_LABELS,
    SOURCE_LABELS,
    VALIDATION_LABELS,
    AppTablePage,
    AppTableView,
    BatchEvidenceView,
    BatchRejectionView,
    BatchStatus,
    BatchStepView,
    ConsumerView,
    DataFailureCode,
    LineageEdgeView,
    LineageInstanceView,
    LineageNodeView,
    LineageView,
    QualityRuleInput,
    QualityRuleView,
    RecordPage,
    RecordPatchInput,
    RecordView,
    RecoveryCreateInput,
    RecoveryDecision,
    RecoveryPage,
    RecoveryRecordView,
    RecoveryRunView,
    SourceDependencyView,
    SourcePage,
    SourcePatchInput,
    SourceStatus,
    SourceSummaryView,
    SourceView,
    StructureCandidateInput,
    StructureCandidateView,
    StructureChangeView,
    SyncBatchInput,
    SyncBatchPage,
    SyncBatchView,
    TableFieldView,
    ValidationState,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.ontology.governance_store import mark_dependency_revalidation

PrincipalName = Callable[[UUID], str | None]


class DataFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


def _text_list(values: Any) -> list[str]:
    return [str(item) for item in values]


def _decimal_text(value: Decimal | int | float | None) -> str:
    if value is None:
        raise ValueError("阈值不能为空")
    number = Decimal(str(value))
    return format(number.normalize(), "f")


def _age_label(seconds: int) -> str:
    if seconds % 86400 == 0:
        return f"{seconds // 86400} 天"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} 小时"
    if seconds % 60 == 0:
        return f"{seconds // 60} 分钟"
    return f"{seconds} 秒"


class DataOnboarding:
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
            raise DataFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise DataFailure(403, DataFailureCode.DENIED.value, "当前请求超出授权动作")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: str,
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
                resource_id=uuid5(NAMESPACE_URL, f"senly:data:{resource_id}"),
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
        scope: dict[str, str],
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        lock_key = f"data:command:{scope['environment']}:{scope['organization']}:{operation}:{key}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == scope["environment"],
                    store.command.c.organization_id == scope["organization"],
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
            raise DataFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        raise DataFailure(422, "PRINCIPAL_NAME_UNAVAILABLE", "当前范围无法确认人员姓名")

    def _product_row(
        self, connection: Connection, scope: dict[str, str], resource_id: UUID,
        revision: str | None = None,
    ) -> RowMapping:
        table = store.product_revision
        statement = select(table).where(
            table.c.environment_id == scope["environment"],
            table.c.organization_id == scope["organization"],
            table.c.resource_id == str(resource_id),
        )
        if revision is not None:
            statement = statement.where(table.c.revision == int(revision))
        row = connection.execute(statement.order_by(table.c.revision.desc()).limit(1)).mappings().one_or_none()
        if row is None:
            raise DataFailure(404, DataFailureCode.UNAVAILABLE.value, "当前范围没有该数据产品修订")
        return row

    def _product_sources(
        self, connection: Connection, scope: dict[str, str], ids: list[UUID],
    ) -> dict[UUID, RowMapping]:
        if len(ids) != len(set(ids)):
            raise DataFailure(422, DataFailureCode.INVALID.value, "数据产品来源不能重复")
        source = store.source_connection
        rows = connection.execute(select(source).where(
            source.c.environment_id == scope["environment"],
            source.c.organization_id == scope["organization"],
            source.c.resource_id.in_(ids),
        ).order_by(source.c.resource_id).with_for_update(read=True)).mappings().all()
        if len(rows) != len(ids):
            raise DataFailure(404, DataFailureCode.UNAVAILABLE.value, "当前范围没有全部数据产品来源")
        return {row["resource_id"]: row for row in rows}

    def _lock_product(self, connection: Connection, scope: dict[str, str], resource_id: UUID) -> None:
        lock = f"data:product:{scope['environment']}:{scope['organization']}:{resource_id}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock, 0))))

    def get_product(
        self, context: TrustedExecutionContext, resource_id: UUID, revision: str | None,
    ) -> DataProductView:
        self._require_action(context, "data_product.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return DataProductView.model_validate(
                self._product_row(connection, scope, resource_id, revision)["payload"]
            )

    def list_products(
        self, context: TrustedExecutionContext, *, source_id: UUID | None,
        owner_id: UUID | None, status: DataResourceStatus | None,
        quality_state: DataQualityState | None, search: str | None,
        cursor: UUID | None, limit: int,
    ) -> DataProductPage:
        self._require_action(context, "data_product.read")
        table = store.product_revision
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            latest = select(table.c.resource_id, table.c.payload).where(
                table.c.environment_id == scope["environment"],
                table.c.organization_id == scope["organization"],
            ).distinct(table.c.resource_id).order_by(table.c.resource_id, table.c.revision.desc()).subquery()
            definitions = latest.c.payload["definition"]
            statement = select(latest.c.payload)
            if source_id is not None:
                statement = statement.where(definitions["source_ids"].contains([str(source_id)]))
            if owner_id is not None:
                statement = statement.where(definitions["owner_id"].astext == str(owner_id))
            if status is not None:
                statement = statement.where(latest.c.payload["status"].astext == status.value)
            if quality_state is not None:
                statement = statement.where(latest.c.payload["quality_state"].astext == quality_state.value)
            if search is not None:
                statement = statement.where(definitions["name"].astext.icontains(search, autoescape=True))
            if cursor is not None:
                statement = statement.where(latest.c.resource_id > str(cursor))
            payloads = connection.scalars(statement.order_by(latest.c.resource_id).limit(limit + 1)).all()
        items = [DataProductView.model_validate(payload) for payload in payloads[:limit]]
        return DataProductPage(items=items, next_cursor=str(items[-1].resource_id) if len(payloads) > limit else None)

    def save_product(
        self, context: TrustedExecutionContext, definition: DataProductDefinition, key: str,
        resource_id: UUID | None = None, expected_version: str | None = None,
    ) -> DataProductView:
        operation = "data_product.create" if resource_id is None else "data_product.update_draft"
        self._require_action(context, operation)
        digest = _digest({"resource_id": str(resource_id), "actor": str(context.executor_id),
                          "version": expected_version, "definition": definition.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, operation, key, digest)
            if replay is not None:
                return DataProductView.model_validate(replay)
            revision = version = 1
            if resource_id is None:
                resource_id = uuid4()
            else:
                self._lock_product(connection, scope, resource_id)
                row = self._product_row(connection, scope, resource_id)
                if expected_version is None:
                    raise DataFailure(428, DataFailureCode.VERSION_REQUIRED.value, "编辑需要当前版本")
                if expected_version != row["payload"]["version"]:
                    raise DataFailure(409, DataFailureCode.CONFLICT.value, "数据产品版本已经变化")
                revision = int(row["revision"]) + 1
                version = int(expected_version) + 1
            self._product_sources(connection, scope, definition.source_ids)
            view = DataProductView(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=resource_id, revision=str(revision), version=str(version),
                status=DataResourceStatus.Draft, created_by=context.executor_id, created_at=now,
                updated_at=now, validation_revision=None, validation_ref=None, active_publication=None,
                quality_state=DataQualityState.NOT_CHECKED, watermark=None, last_sync_ref=None,
                operation_result_ref=None, lineage_ref=None, consumer_set_ref=None, restriction_ref=None,
                definition=definition,
            )
            payload = view.model_dump(mode="json")
            connection.execute(store.product_revision.insert().values(
                environment_id=scope["environment"], organization_id=scope["organization"],
                resource_id=str(resource_id), revision=revision, payload=payload, source_snapshot=[],
            ))
            self._audit(connection, context, resource_id=str(resource_id), event_type=operation,
                        object_ref=f"data_product/{resource_id}", object_version=version,
                        evidence=[str(item) for item in definition.source_ids])
            self._remember(connection, context, operation=operation, key=key, digest=digest,
                           resource_id=str(resource_id), version=version, response=payload)
            return view

    def sync_product(
        self, context: TrustedExecutionContext, resource_id: UUID, body: DataSyncInput, key: str,
    ) -> DataProductView:
        operation = "data_product.sync"
        self._require_action(context, operation)
        if body.mode is not DataSyncMode.INCREMENTAL or any((body.cursor_ref, body.range_ref, body.backfill_approval_ref)):
            raise DataFailure(409, DataFailureCode.DEPENDENCY.value, "当前数据产品只能采集已登记增量批次")
        digest = _digest({"resource_id": str(resource_id), "actor": str(context.executor_id),
                          **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, operation, key, digest)
            if replay is not None:
                return DataProductView.model_validate(replay)
            self._lock_product(connection, scope, resource_id)
            row = self._product_row(connection, scope, resource_id)
            product = DataProductView.model_validate(row["payload"])
            if body.revision != product.revision:
                raise DataFailure(409, DataFailureCode.CONFLICT.value, "数据产品修订已变化")
            sources = self._product_sources(connection, scope, product.definition.source_ids)
            versions = {item.source_id: item.source_version for item in body.source_versions}
            if set(versions) != set(sources) or len(versions) != len(body.source_versions):
                raise DataFailure(409, DataFailureCode.DEPENDENCY.value, "批次来源与当前产品定义不一致")
            batches: list[dict[str, str]] = []
            batch_table = store.sync_batch
            checkpoint_table = store.sync_checkpoint
            for identifier, source in sources.items():
                if source["status"] != SourceStatus.NORMAL.value or source["schema_version"] != versions[identifier]:
                    raise DataFailure(409, DataFailureCode.DEPENDENCY.value, "来源不可用或 Schema 版本变化")
                checkpoint = connection.execute(select(checkpoint_table).where(
                    checkpoint_table.c.environment_id == scope["environment"],
                    checkpoint_table.c.organization_id == scope["organization"],
                    checkpoint_table.c.source_id == source["source_id"],
                    checkpoint_table.c.partition_key == "default",
                    checkpoint_table.c.source_version == versions[identifier],
                )).mappings().one_or_none()
                if checkpoint is None:
                    raise DataFailure(409, DataFailureCode.DEPENDENCY.value, "当前来源缺少已核验检查点")
                batch = connection.execute(select(batch_table).where(
                    batch_table.c.environment_id == scope["environment"],
                    batch_table.c.organization_id == scope["organization"],
                    batch_table.c.source_id == source["source_id"],
                    batch_table.c.batch_id == checkpoint["batch_id"],
                    batch_table.c.status == BatchStatus.SUCCEEDED.value,
                    batch_table.c.counts_reconciled.is_(True),
                )).mappings().one_or_none()
                if batch is None:
                    raise DataFailure(409, DataFailureCode.DEPENDENCY.value, "当前来源缺少已核对原批次")
                batches.append({"source_id": str(identifier), "schema_version": versions[identifier],
                                "batch_id": batch["batch_id"], "watermark": checkpoint["watermark"],
                                "checkpoint": checkpoint["cursor_ref"]})
            version = int(product.version) + 1
            sync_ref = f"data_product/{resource_id}/{product.revision}/sync/{version}"
            view = product.model_copy(update={"version": str(version), "updated_at": datetime.now(UTC),
                                              "last_sync_ref": sync_ref, "operation_result_ref": sync_ref})
            payload = view.model_dump(mode="json")
            table = store.product_revision
            connection.execute(table.update().where(
                table.c.environment_id == scope["environment"],
                table.c.organization_id == scope["organization"],
                table.c.resource_id == str(resource_id), table.c.revision == int(product.revision),
            ).values(payload=payload, source_snapshot=batches))
            self._audit(connection, context, resource_id=str(resource_id), event_type=operation,
                        object_ref=sync_ref, object_version=version,
                        evidence=[batch["batch_id"] for batch in batches])
            self._remember(connection, context, operation=operation, key=key, digest=digest,
                           resource_id=str(resource_id), version=version, response=payload)
            return view

    # 数据来源

    def _source_row(
        self, connection: Connection, scope: dict[str, str], source_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.source_connection).where(
            store.source_connection.c.environment_id == scope["environment"],
            store.source_connection.c.organization_id == scope["organization"],
            store.source_connection.c.source_id == source_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise DataFailure(
                404, DataFailureCode.UNAVAILABLE.value, "当前范围没有对应数据来源"
            )
        return row

    def _source_view(self, row: RowMapping) -> SourceView:
        status = SourceStatus(str(row["status"]))
        validation = ValidationState(str(row["validation_state"]))
        return SourceView(
            source_id=str(row["source_id"]),
            resource_id=row["resource_id"],
            name=str(row["name"]),
            kind=str(row["kind"]),
            kind_label=KIND_LABELS[str(row["kind"])],
            system=str(row["system"]),
            owner_name=str(row["owner_name"]),
            scope=str(row["scope"]),
            frequency=str(row["frequency"]),
            watermark_field=str(row["watermark_field"]),
            key_fields=_text_list(row["key_fields"]),
            license=str(row["license"]),
            api_id=str(row["api_id"]),
            credential_ref=str(row["credential_ref"]),
            schema_version=str(row["schema_version"]),
            last_batch_id=row["last_batch_id"],
            status=status.value,
            status_label=SOURCE_LABELS[status],
            read_count=int(row["read_count"]),
            rejected_count=int(row["rejected_count"]),
            validation_state=validation.value,
            validation_label=VALIDATION_LABELS[validation],
            validated_at=(
                None if row["validated_at"] is None else self._time(row["validated_at"])
            ),
            updated_at=self._time(row["updated_at"]),
            version=str(row["version"]),
            can_configure=True,
        )

    def _source_replay_view(
        self,
        connection: Connection,
        scope: dict[str, str],
        source_id: str,
        response: dict[str, Any],
    ) -> SourceView:
        if "resource_id" not in response:
            row = self._source_row(connection, scope, source_id, lock=False)
            response = {**response, "resource_id": row["resource_id"]}
        return SourceView.model_validate(response)

    def list_sources(
        self,
        context: TrustedExecutionContext,
        *,
        status: SourceStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> SourcePage:
        self._require_action(context, "source_connection.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.source_connection.c.environment_id == scope["environment"],
                store.source_connection.c.organization_id == scope["organization"],
            ]
            if status is not None:
                conditions.append(store.source_connection.c.status == status.value)
            if query is not None and query.strip():
                pattern = f"%{query.strip()}%"
                conditions.append(
                    store.source_connection.c.name.ilike(pattern)
                    | store.source_connection.c.system.ilike(pattern)
                    | store.source_connection.c.owner_name.ilike(pattern)
                    | store.source_connection.c.source_id.ilike(pattern)
                )
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.source_connection).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.source_connection)
                    .where(*conditions)
                    .order_by(store.source_connection.c.source_id)
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
        items = [self._source_view(row) for row in rows]
        return SourcePage(
            items=items,
            next_cursor=str(offset + limit) if offset + limit < total else None,
            total=total,
            as_of=datetime.now(UTC),
        )

    def source_summary(self, context: TrustedExecutionContext) -> SourceSummaryView:
        self._require_action(context, "source_connection.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.source_connection).where(
                        store.source_connection.c.environment_id == scope["environment"],
                        store.source_connection.c.organization_id == scope["organization"],
                    )
                )
                .mappings()
                .all()
            )
            incremental = int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM data.sync_batch "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND mode<>'全量'"
                    ),
                    scope,
                ).scalar_one()
            )
            quarantined = int(
                connection.execute(
                    text(
                        "SELECT coalesce(sum(quarantined_count),0) FROM data.sync_batch "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND parent_batch_id IS NULL"
                    ),
                    scope,
                ).scalar_one()
            )
            pending = int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM data.structure_change "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND status<>'已完成兼容'"
                    ),
                    scope,
                ).scalar_one()
            )
        counts: dict[str, int] = {}
        for row in rows:
            counts[str(row["status"])] = counts.get(str(row["status"]), 0) + 1
        return SourceSummaryView(
            counts=counts,
            total=len(rows),
            incremental_batches=incremental,
            quarantined_rows=quarantined,
            pending_changes=pending,
            as_of=datetime.now(UTC),
        )

    def get_source(self, context: TrustedExecutionContext, source_id: str) -> SourceView:
        self._require_action(context, "source_connection.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._source_view(self._source_row(connection, scope, source_id, lock=False))

    def update_source(
        self,
        context: TrustedExecutionContext,
        source_id: str,
        body: SourcePatchInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> SourceView:
        self._require_action(context, "source_connection.update")
        if expected is None:
            raise DataFailure(
                428, DataFailureCode.VERSION_REQUIRED.value, "更新数据来源需要当前版本"
            )
        digest = _digest({"source_id": source_id, **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "updateSourceConnection", key, digest)
            if replay is not None:
                return self._source_replay_view(connection, scope, source_id, replay)
            row = self._source_row(connection, scope, source_id, lock=True)
            if str(row["version"]) != expected:
                raise DataFailure(
                    409, DataFailureCode.CONFLICT.value, "数据来源已被更新，请读取当前版本"
                )
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                update(store.source_connection)
                .where(
                    store.source_connection.c.environment_id == scope["environment"],
                    store.source_connection.c.organization_id == scope["organization"],
                    store.source_connection.c.source_id == source_id,
                )
                .values(
                    name=body.name,
                    kind=body.kind,
                    license=body.license,
                    api_id=body.api_id,
                    credential_ref=body.credential_ref,
                    owner_name=body.owner_name,
                    scope=body.scope,
                    frequency=body.frequency,
                    validation_state=ValidationState.NOT_RUN.value,
                    validated_at=None,
                    updated_at=now,
                    version=version,
                )
            )
            if any(row[name] != getattr(body, name) for name in ("kind", "api_id", "scope", "license")):
                mark_dependency_revalidation(connection, context, "SOURCE", row["resource_id"])
            self._audit(
                connection,
                context,
                resource_id=row["source_id"],
                event_type="updateSourceConnection",
                object_ref=f"data.source_connection/{source_id}",
                object_version=version,
                evidence=[body.api_id, body.credential_ref],
            )
            view = self._source_view(
                self._source_row(connection, scope, source_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="updateSourceConnection",
                key=key,
                digest=digest,
                resource_id=source_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def validate_source(
        self,
        context: TrustedExecutionContext,
        source_id: str,
        key: str,
    ) -> SourceView:
        self._require_action(context, "source_connection.validate")
        digest = _digest({"source_id": source_id, "operation": "validate"})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "validateSourceConnection", key, digest)
            if replay is not None:
                return self._source_replay_view(connection, scope, source_id, replay)
            row = self._source_row(connection, scope, source_id, lock=True)
            now = datetime.now(UTC)
            problems: list[str] = []
            if not str(row["api_id"]).strip():
                problems.append("接口标识为空")
            if not str(row["credential_ref"]).strip():
                problems.append("凭证引用为空")
            if not str(row["scope"]).strip():
                problems.append("允许范围为空")
            if not _text_list(row["key_fields"]):
                problems.append("业务主键为空")
            passed = not problems
            state = ValidationState.PASSED if passed else ValidationState.FAILED
            version = int(row["version"]) + 1
            connection.execute(
                update(store.source_connection)
                .where(
                    store.source_connection.c.environment_id == scope["environment"],
                    store.source_connection.c.organization_id == scope["organization"],
                    store.source_connection.c.source_id == source_id,
                )
                .values(
                    validation_state=state.value,
                    validated_at=now,
                    updated_at=now,
                    version=version,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=row["source_id"],
                event_type="validateSourceConnection",
                object_ref=f"data.source_connection/{source_id}",
                object_version=version,
                evidence=[str(row["api_id"]), state.value],
                outcome=Outcome.Succeeded if passed else Outcome.Failed,
            )
            if not passed:
                raise DataFailure(
                    409,
                    "DATA_CONNECTION_INVALID",
                    "连接配置校验未通过：" + "；".join(problems),
                )
            view = self._source_view(
                self._source_row(connection, scope, source_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="validateSourceConnection",
                key=key,
                digest=digest,
                resource_id=source_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    # 质量规则

    def get_quality_rule(
        self, context: TrustedExecutionContext, source_id: str
    ) -> QualityRuleView:
        self._require_action(context, "source_connection.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            self._source_row(connection, scope, source_id, lock=False)
            row = (
                connection.execute(
                    select(store.source_quality_rule).where(
                        store.source_quality_rule.c.environment_id == scope["environment"],
                        store.source_quality_rule.c.organization_id == scope["organization"],
                        store.source_quality_rule.c.source_id == source_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise DataFailure(
                    404, DataFailureCode.UNAVAILABLE.value, "当前来源尚未登记更新与质量规则"
                )
            return self._quality_view(row)

    def _quality_view(self, row: RowMapping) -> QualityRuleView:
        return QualityRuleView(
            source_id=str(row["source_id"]),
            frequency=str(row["frequency"]),
            watermark_field=str(row["watermark_field"]),
            key_fields=_text_list(row["key_fields"]),
            null_ratio_limit=_decimal_text(row["null_ratio_limit"]),
            duplicate_ratio_limit=_decimal_text(row["duplicate_ratio_limit"]),
            maximum_age_seconds=int(row["maximum_age_seconds"]),
            maximum_age_label=_age_label(int(row["maximum_age_seconds"])),
            deletion_policy=str(row["deletion_policy"]),
            updated_at=self._time(row["updated_at"]),
            updated_by=str(row["updated_by"]),
            version=str(row["version"]),
        )

    def save_quality_rule(
        self,
        context: TrustedExecutionContext,
        source_id: str,
        body: QualityRuleInput,
        expected: str | None,
        key: str,
        actor_name: str,
    ) -> QualityRuleView:
        self._require_action(context, "source_connection.update_quality_rule")
        if expected is None:
            raise DataFailure(
                428, DataFailureCode.VERSION_REQUIRED.value, "保存质量规则需要当前版本"
            )
        key_fields = [item.strip() for item in body.key_fields.split("+")]
        if any(not item for item in key_fields):
            raise DataFailure(422, DataFailureCode.INVALID.value, "关键字段不能包含空项")
        digest = _digest({"source_id": source_id, **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "saveQualityRule", key, digest)
            if replay is not None:
                return QualityRuleView.model_validate(replay)
            source = self._source_row(connection, scope, source_id, lock=True)
            row = (
                connection.execute(
                    select(store.source_quality_rule)
                    .where(
                        store.source_quality_rule.c.environment_id == scope["environment"],
                        store.source_quality_rule.c.organization_id == scope["organization"],
                        store.source_quality_rule.c.source_id == source_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise DataFailure(
                    404, DataFailureCode.UNAVAILABLE.value, "当前来源尚未登记更新与质量规则"
                )
            if str(row["version"]) != expected:
                raise DataFailure(
                    409, DataFailureCode.CONFLICT.value, "质量规则已被更新，请读取当前版本"
                )
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                update(store.source_quality_rule)
                .where(
                    store.source_quality_rule.c.environment_id == scope["environment"],
                    store.source_quality_rule.c.organization_id == scope["organization"],
                    store.source_quality_rule.c.source_id == source_id,
                )
                .values(
                    frequency=body.frequency,
                    watermark_field=body.watermark_field,
                    key_fields=key_fields,
                    null_ratio_limit=body.null_ratio_limit,
                    duplicate_ratio_limit=body.duplicate_ratio_limit,
                    maximum_age_seconds=body.maximum_age_seconds,
                    deletion_policy=body.deletion_policy,
                    updated_at=now,
                    updated_by=str(context.initiator_id),
                    version=version,
                )
            )
            connection.execute(
                update(store.source_connection)
                .where(
                    store.source_connection.c.environment_id == scope["environment"],
                    store.source_connection.c.organization_id == scope["organization"],
                    store.source_connection.c.source_id == source_id,
                )
                .values(
                    frequency=body.frequency,
                    watermark_field=body.watermark_field,
                    key_fields=key_fields,
                    updated_at=now,
                    version=int(source["version"]) + 1,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=source["source_id"],
                event_type="saveQualityRule",
                object_ref=f"data.source_quality_rule/{source_id}",
                object_version=version,
                evidence=[body.watermark_field, "+".join(key_fields)],
            )
            view = self._quality_view(
                connection.execute(
                    select(store.source_quality_rule).where(
                        store.source_quality_rule.c.environment_id == scope["environment"],
                        store.source_quality_rule.c.organization_id == scope["organization"],
                        store.source_quality_rule.c.source_id == source_id,
                    )
                )
                .mappings()
                .one()
            )
            self._remember(
                connection,
                context,
                operation="saveQualityRule",
                key=key,
                digest=digest,
                resource_id=source_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    # 同步批次

    def _batch_view(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> SyncBatchView:
        source = self._source_row(connection, scope, str(row["source_id"]), lock=False)
        status = BatchStatus(str(row["status"]))
        evidence = (
            connection.execute(
                select(store.sync_evidence)
                .where(
                    store.sync_evidence.c.environment_id == scope["environment"],
                    store.sync_evidence.c.organization_id == scope["organization"],
                    store.sync_evidence.c.batch_id == str(row["batch_id"]),
                )
                .order_by(store.sync_evidence.c.ordinal)
            )
            .mappings()
            .all()
        )
        rejections = (
            connection.execute(
                select(store.sync_rejection)
                .where(
                    store.sync_rejection.c.environment_id == scope["environment"],
                    store.sync_rejection.c.organization_id == scope["organization"],
                    store.sync_rejection.c.batch_id == str(row["batch_id"]),
                )
                .order_by(store.sync_rejection.c.ordinal)
            )
            .mappings()
            .all()
        )
        accepted = int(row["accepted_count"])
        quarantined = int(row["quarantined_count"])
        steps = [
            BatchStepView(
                label="1 · 读取来源",
                detail=(
                    f"{self._time(row['started_at']).isoformat()} / "
                    f"{source['kind']} / {source['schema_version']}"
                ),
                state="已记录",
            ),
            BatchStepView(
                label="2 · Schema 与主键核查",
                detail=(
                    "+".join(_text_list(source["key_fields"]))
                    + f"；当前约束版本 {source['schema_version']}"
                ),
                state="阻断" if status is BatchStatus.SCHEMA_BLOCKED else "已核查",
            ),
            BatchStepView(
                label="3 · 质量与授权范围",
                detail=str(row["reason"]),
                state="存在隔离" if quarantined else "通过",
            ),
            BatchStepView(
                label="4 · 检查点与接收回执",
                detail=(
                    f"{row['watermark']}；接收 {accepted} 行"
                    + ("" if row["counts_reconciled"] else "；计数尚未对账")
                ),
                state="部分接收" if quarantined else "完成",
            ),
        ]
        return SyncBatchView(
            batch_id=str(row["batch_id"]),
            source_id=str(row["source_id"]),
            source_name=str(source["name"]),
            source_protocol=KIND_LABELS[str(source["kind"])],
            source_schema=str(source["schema_version"]),
            source_owner=str(source["owner_name"]),
            mode=str(row["mode"]),
            read=int(row["read_count"]),
            accepted=accepted,
            quarantined=quarantined,
            deduplicated=int(row["deduplicated_count"]),
            status=status.value,
            status_label=BATCH_LABELS[status],
            started_at=self._time(row["started_at"]),
            finished_at=self._time(row["finished_at"]),
            watermark=str(row["watermark"]),
            reason=str(row["reason"]),
            run_id=row["run_id"],
            parent_batch_id=row["parent_batch_id"],
            counts_reconciled=bool(row["counts_reconciled"]),
            steps=steps,
            evidence=[
                BatchEvidenceView(
                    rule=str(item["rule"]),
                    target=str(item["target"]),
                    expected=str(item["expected"]),
                    handling=str(item["handling"]),
                    state=str(item["state"]),
                )
                for item in evidence
            ],
            rejections=[
                BatchRejectionView(
                    rejection_id=str(item["rejection_id"]),
                    subject=str(item["subject"]),
                    field=str(item["field"]),
                    handling=str(item["handling"]),
                    state=str(item["state"]),
                )
                for item in rejections
            ],
            version=str(row["version"]),
        )

    def list_batches(
        self,
        context: TrustedExecutionContext,
        *,
        status: BatchStatus | None,
        query: str | None,
        source_id: str | None,
        cursor: str | None,
        limit: int,
    ) -> SyncBatchPage:
        self._require_action(context, "data_sync.read")
        offset = 0 if cursor is None else int(cursor)
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.sync_batch.c.environment_id == scope["environment"],
                store.sync_batch.c.organization_id == scope["organization"],
            ]
            if status is not None:
                conditions.append(store.sync_batch.c.status == status.value)
            if source_id is not None:
                conditions.append(store.sync_batch.c.source_id == source_id)
            if query is not None and query.strip():
                pattern = f"%{query.strip()}%"
                matching = select(store.source_connection.c.source_id).where(
                    store.source_connection.c.environment_id == scope["environment"],
                    store.source_connection.c.organization_id == scope["organization"],
                    store.source_connection.c.name.ilike(pattern),
                )
                conditions.append(
                    store.sync_batch.c.batch_id.ilike(pattern)
                    | store.sync_batch.c.reason.ilike(pattern)
                    | store.sync_batch.c.source_id.in_(matching)
                )
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.sync_batch).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.sync_batch)
                    .where(*conditions)
                    .order_by(
                        store.sync_batch.c.started_at.desc(), store.sync_batch.c.batch_id
                    )
                    .offset(offset)
                    .limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._batch_view(connection, scope, row) for row in rows]
        return SyncBatchPage(
            items=items,
            next_cursor=str(offset + limit) if offset + limit < total else None,
            total=total,
            as_of=datetime.now(UTC),
            reconciliation=(
                "每个批次满足：读取行数 = 接收行数 + 隔离行数 + 去重行数。"
                "定向重放为独立尝试，引用原批次，重放记录不与原批次重复相加为业务总量。"
            ),
        )

    def get_batch(self, context: TrustedExecutionContext, batch_id: str) -> SyncBatchView:
        self._require_action(context, "data_sync.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.sync_batch).where(
                        store.sync_batch.c.environment_id == scope["environment"],
                        store.sync_batch.c.organization_id == scope["organization"],
                        store.sync_batch.c.batch_id == batch_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise DataFailure(
                    404, DataFailureCode.UNAVAILABLE.value, "当前范围没有对应同步批次"
                )
            return self._batch_view(connection, scope, row)

    def register_batch(
        self,
        context: TrustedExecutionContext,
        body: SyncBatchInput,
        key: str,
    ) -> SyncBatchView:
        self._require_action(context, "data_sync.write")
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "registerSyncBatch", key, digest)
            if replay is not None:
                return SyncBatchView.model_validate(replay)
            source = self._source_row(connection, scope, body.source_id, lock=True)
            if body.read != body.accepted + body.quarantined + body.deduplicated:
                raise DataFailure(
                    422,
                    "DATA_COUNTS_UNRECONCILED",
                    "读取行数必须等于接收、隔离与去重行数之和",
                )
            if body.finished_at < body.started_at:
                raise DataFailure(422, DataFailureCode.INVALID.value, "完成时间不能早于开始时间")
            duplicate = connection.execute(
                select(store.sync_batch.c.batch_id).where(
                    store.sync_batch.c.environment_id == scope["environment"],
                    store.sync_batch.c.organization_id == scope["organization"],
                    store.sync_batch.c.batch_id == body.batch_id,
                )
            ).one_or_none()
            if duplicate is not None:
                raise DataFailure(409, "DATA_BATCH_EXISTS", "该批次编号已经登记")
            directed_replay = body.mode == "定向重放"
            if directed_replay and body.parent_batch_id is None:
                raise DataFailure(422, DataFailureCode.INVALID.value, "定向重放需要原批次编号")
            if body.parent_batch_id is not None:
                parent = connection.execute(
                    select(store.sync_batch.c.batch_id).where(
                        store.sync_batch.c.environment_id == scope["environment"],
                        store.sync_batch.c.organization_id == scope["organization"],
                        store.sync_batch.c.source_id == body.source_id,
                        store.sync_batch.c.batch_id == body.parent_batch_id,
                    )
                ).one_or_none()
                if parent is None:
                    raise DataFailure(
                        404, DataFailureCode.UNAVAILABLE.value, "当前来源没有对应原批次"
                    )
            connection.execute(
                store.sync_batch.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    batch_id=body.batch_id,
                    source_id=body.source_id,
                    mode=body.mode,
                    read_count=body.read,
                    accepted_count=body.accepted,
                    quarantined_count=body.quarantined,
                    deduplicated_count=body.deduplicated,
                    status=body.status.value,
                    started_at=body.started_at,
                    finished_at=body.finished_at,
                    watermark=body.watermark,
                    reason=body.reason,
                    run_id=body.run_id,
                    parent_batch_id=body.parent_batch_id,
                    counts_reconciled=True,
                    version=1,
                )
            )
            for index, item in enumerate(body.evidence):
                connection.execute(
                    store.sync_evidence.insert().values(
                        environment_id=scope["environment"],
                        organization_id=scope["organization"],
                        evidence_id=f"{body.batch_id}-E{index + 1:02d}",
                        batch_id=body.batch_id,
                        ordinal=index,
                        rule=item.rule,
                        target=item.target,
                        expected=item.expected,
                        handling=item.handling,
                        state=item.state,
                    )
                )
            for index, item in enumerate(body.rejections):
                connection.execute(
                    store.sync_rejection.insert().values(
                        environment_id=scope["environment"],
                        organization_id=scope["organization"],
                        rejection_id=item.rejection_id,
                        batch_id=body.batch_id,
                        ordinal=index,
                        subject=item.subject,
                        field=item.field,
                        handling=item.handling,
                        state=item.state,
                    )
                )
            if not directed_replay and body.status in (
                BatchStatus.SUCCEEDED,
                BatchStatus.DELAY_RECOVERED,
            ):
                checkpoint = store.sync_checkpoint
                checkpoint_values = {
                    "cursor_ref": body.watermark,
                    "source_version": str(source["schema_version"]),
                    "watermark": body.watermark,
                    "batch_id": body.batch_id,
                    "verified_at": body.finished_at,
                }
                statement = insert(checkpoint).values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    source_id=body.source_id,
                    partition_key=body.partition_key,
                    version=1,
                    **checkpoint_values,
                )
                connection.execute(
                    statement.on_conflict_do_update(
                        constraint="checkpoint_identity",
                        set_={**checkpoint_values, "version": checkpoint.c.version + 1},
                    )
                )
            if not directed_replay:
                source_status = self._batch_source_status(body.status, str(source["status"]))
                connection.execute(
                    update(store.source_connection)
                    .where(
                        store.source_connection.c.environment_id == scope["environment"],
                        store.source_connection.c.organization_id == scope["organization"],
                        store.source_connection.c.source_id == body.source_id,
                    )
                    .values(
                        last_batch_id=body.batch_id,
                        read_count=int(source["read_count"]) + body.accepted,
                        rejected_count=int(source["rejected_count"]) + body.quarantined,
                        status=source_status.value,
                        updated_at=body.finished_at,
                        version=int(source["version"]) + 1,
                    )
                )
            row = (
                connection.execute(
                    select(store.sync_batch).where(
                        store.sync_batch.c.environment_id == scope["environment"],
                        store.sync_batch.c.organization_id == scope["organization"],
                        store.sync_batch.c.batch_id == body.batch_id,
                    )
                )
                .mappings()
                .one()
            )
            self._audit(
                connection,
                context,
                resource_id=str(source["source_id"]),
                event_type="registerSyncBatch",
                object_ref=f"data.sync_batch/{body.batch_id}",
                object_version=1,
                evidence=[body.batch_id, body.watermark],
                outcome=Outcome.Succeeded,
            )
            view = self._batch_view(connection, scope, row)
            self._remember(
                connection,
                context,
                operation="registerSyncBatch",
                key=key,
                digest=digest,
                resource_id=body.batch_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    @staticmethod
    def _batch_source_status(batch: BatchStatus, current: str) -> SourceStatus:
        if batch is BatchStatus.SCHEMA_BLOCKED:
            return SourceStatus.SCHEMA_CHANGED
        if batch is BatchStatus.QUALITY_QUARANTINED:
            return SourceStatus.QUALITY_QUARANTINED
        if batch is BatchStatus.PARTIAL:
            return SourceStatus.PARTIAL_FAILED
        if batch is BatchStatus.FAILED:
            return SourceStatus.PARTIAL_FAILED
        return SourceStatus(current)

    # 来源依赖

    def source_dependencies(
        self, context: TrustedExecutionContext, source_id: str
    ) -> SourceDependencyView:
        self._require_action(context, "source_connection.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            source_row = self._source_row(connection, scope, source_id, lock=False)
            consumers = (
                connection.execute(
                    select(store.data_consumer)
                    .where(
                        store.data_consumer.c.environment_id == scope["environment"],
                        store.data_consumer.c.organization_id == scope["organization"],
                        store.data_consumer.c.source_id == source_id,
                    )
                    .order_by(store.data_consumer.c.ordinal)
                )
                .mappings()
                .all()
            )
            changes = (
                connection.execute(
                    select(store.structure_change)
                    .where(
                        store.structure_change.c.environment_id == scope["environment"],
                        store.structure_change.c.organization_id == scope["organization"],
                        store.structure_change.c.source_id == source_id,
                    )
                    .order_by(store.structure_change.c.ordinal)
                )
                .mappings()
                .all()
            )
            batches = (
                connection.execute(
                    select(store.sync_batch)
                    .where(
                        store.sync_batch.c.environment_id == scope["environment"],
                        store.sync_batch.c.organization_id == scope["organization"],
                        store.sync_batch.c.source_id == source_id,
                    )
                    .order_by(store.sync_batch.c.started_at.desc())
                )
                .mappings()
                .all()
            )
            return SourceDependencyView(
                source=self._source_view(source_row),
                consumers=[
                    ConsumerView(
                        consumer_id=str(item["consumer_id"]),
                        name=str(item["name"]),
                        kind=str(item["kind"]),
                        revision=str(item["revision"]),
                        owner_name=str(item["owner_name"]),
                        open_work_ref=item["open_work_ref"],
                        impact=str(item["impact"]),
                    )
                    for item in consumers
                ],
                changes=[self._change_view(item) for item in changes],
                batches=[self._batch_view(connection, scope, item) for item in batches],
                as_of=datetime.now(UTC),
            )

    @staticmethod
    def _change_view(row: RowMapping) -> StructureChangeView:
        return StructureChangeView(
            change_id=str(row["change_id"]),
            source_id=str(row["source_id"]),
            field=str(row["field"]),
            change=str(row["change"]),
            compatibility=str(row["compatibility"]),
            impact=str(row["impact"]),
            batch_id=str(row["batch_id"]),
            status=str(row["status"]),
        )

    # 依赖关系

    def lineage(self, context: TrustedExecutionContext) -> LineageView:
        self._require_action(context, "data_lineage.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            sources = (
                connection.execute(
                    select(store.source_connection)
                    .where(
                        store.source_connection.c.environment_id == scope["environment"],
                        store.source_connection.c.organization_id == scope["organization"],
                    )
                    .order_by(store.source_connection.c.source_id)
                )
                .mappings()
                .all()
            )
            consumers = (
                connection.execute(
                    select(store.data_consumer)
                    .where(
                        store.data_consumer.c.environment_id == scope["environment"],
                        store.data_consumer.c.organization_id == scope["organization"],
                    )
                    .order_by(store.data_consumer.c.ordinal)
                )
                .mappings()
                .all()
            )
            relations = (
                connection.execute(
                    select(store.data_relation)
                    .where(
                        store.data_relation.c.environment_id == scope["environment"],
                        store.data_relation.c.organization_id == scope["organization"],
                    )
                    .order_by(store.data_relation.c.ordinal)
                )
                .mappings()
                .all()
            )
            changes = (
                connection.execute(
                    select(store.structure_change)
                    .where(
                        store.structure_change.c.environment_id == scope["environment"],
                        store.structure_change.c.organization_id == scope["organization"],
                    )
                    .order_by(store.structure_change.c.ordinal)
                )
                .mappings()
                .all()
            )
        nodes: list[LineageNodeView] = []
        for row in sources:
            nodes.append(
                LineageNodeView(
                    node_id=str(row["source_id"]),
                    label=str(row["name"]),
                    kind="数据来源",
                    detail=str(row["schema_version"]),
                    status=SOURCE_LABELS[SourceStatus(str(row["status"]))],
                )
            )
        for row in consumers:
            nodes.append(
                LineageNodeView(
                    node_id=str(row["consumer_id"]),
                    label=str(row["name"]),
                    kind=str(row["kind"]),
                    detail=str(row["revision"]),
                    status=str(row["impact"]),
                )
            )
        edges: list[LineageEdgeView] = []
        seen: set[tuple[str, str]] = set()
        for row in consumers:
            key = (str(row["source_id"]), str(row["consumer_id"]))
            if key in seen:
                continue
            seen.add(key)
            edges.append(
                LineageEdgeView(
                    source=key[0],
                    target=key[1],
                    label="供给",
                    cardinality="1:N",
                    constraint="按当前发布版本与授权范围读取",
                )
            )
        for row in relations:
            edges.append(
                LineageEdgeView(
                    source=str(row["subject_id"]),
                    target=str(row["object_id"]),
                    label=str(row["relation_label"]),
                    cardinality=str(row["cardinality"]),
                    constraint=str(row["constraint_text"]),
                )
            )
        return LineageView(
            nodes=nodes,
            edges=edges,
            instances=[
                LineageInstanceView(
                    relation=f"{row['subject_label']} → {row['object_label']}",
                    subject=str(row["subject_id"]),
                    object=str(row["object_id"]),
                    constraint=str(row["constraint_text"]),
                    impact=str(row["impact"]),
                )
                for row in relations
            ],
            changes=[self._change_view(row) for row in changes],
            as_of=datetime.now(UTC),
        )

    def lineage_export(self, context: TrustedExecutionContext) -> dict[str, Any]:
        self._require_action(context, "data_lineage.export")
        read_context = context.model_copy(update={"action": "data_lineage.read"})
        return self.lineage(read_context).model_dump(mode="json")

    # 应用数据库

    def _table_view(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> AppTableView:
        source = self._source_row(connection, scope, str(row["source_id"]), lock=False)
        fields = [
            TableFieldView(
                name=str(item["name"]),
                type=str(item["type"]),
                required=bool(item["required"]),
                description=str(item["description"]),
            )
            for item in row["field_definitions"]
        ]
        return AppTableView(
            table_id=str(row["table_id"]),
            name=str(row["name"]),
            owner_name=str(row["owner_name"]),
            scope=str(row["scope"]),
            source_id=str(row["source_id"]),
            source_name=str(source["name"]),
            version=str(row["version"]),
            record_count=int(row["record_count"]),
            field_count=len(fields),
            primary_key=str(row["primary_key"]),
            row_policy=str(row["row_policy"]),
            fields=fields,
            updated_at=self._time(row["updated_at"]),
        )

    def list_tables(self, context: TrustedExecutionContext) -> AppTablePage:
        self._require_action(context, "data_table.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.data_table)
                    .where(
                        store.data_table.c.environment_id == scope["environment"],
                        store.data_table.c.organization_id == scope["organization"],
                    )
                    .order_by(store.data_table.c.table_id)
                )
                .mappings()
                .all()
            )
            return AppTablePage(
                items=[self._table_view(connection, scope, row) for row in rows],
                as_of=datetime.now(UTC),
            )

    def _table_row(
        self, connection: Connection, scope: dict[str, str], table_id: str
    ) -> RowMapping:
        row = (
            connection.execute(
                select(store.data_table).where(
                    store.data_table.c.environment_id == scope["environment"],
                    store.data_table.c.organization_id == scope["organization"],
                    store.data_table.c.table_id == table_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise DataFailure(404, DataFailureCode.UNAVAILABLE.value, "当前范围没有对应数据表")
        return row

    def get_table(self, context: TrustedExecutionContext, table_id: str) -> AppTableView:
        self._require_action(context, "data_table.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._table_view(
                connection, scope, self._table_row(connection, scope, table_id)
            )

    def _record_view(self, row: RowMapping) -> RecordView:
        return RecordView(
            record_id=str(row["record_id"]),
            table_id=str(row["table_id"]),
            values={str(key): str(value) for key, value in row["values"].items()},
            status=str(row["status"]),
            source_version=str(row["source_version"]),
            version=str(row["version"]),
            updated_at=self._time(row["updated_at"]),
        )

    def list_records(
        self, context: TrustedExecutionContext, table_id: str
    ) -> RecordPage:
        self._require_action(context, "data_table.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            table = self._table_row(connection, scope, table_id)
            rows = (
                connection.execute(
                    select(store.data_record)
                    .where(
                        store.data_record.c.environment_id == scope["environment"],
                        store.data_record.c.organization_id == scope["organization"],
                        store.data_record.c.table_id == table_id,
                    )
                    .order_by(store.data_record.c.record_id)
                )
                .mappings()
                .all()
            )
            return RecordPage(
                items=[self._record_view(row) for row in rows],
                total=len(rows),
                as_of=datetime.now(UTC),
                fields=self._table_view(connection, scope, table).fields,
            )

    def update_record(
        self,
        context: TrustedExecutionContext,
        table_id: str,
        record_id: str,
        body: RecordPatchInput,
        expected: str | None,
        key: str,
    ) -> RecordView:
        self._require_action(context, "data_table.write")
        if expected is None:
            raise DataFailure(
                428, DataFailureCode.VERSION_REQUIRED.value, "更新记录需要当前版本"
            )
        digest = _digest(
            {"table_id": table_id, "record_id": record_id, **body.model_dump(mode="json")}
        )
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "updateDataRecord", key, digest)
            if replay is not None:
                return RecordView.model_validate(replay)
            table = self._table_row(connection, scope, table_id)
            row = (
                connection.execute(
                    select(store.data_record)
                    .where(
                        store.data_record.c.environment_id == scope["environment"],
                        store.data_record.c.organization_id == scope["organization"],
                        store.data_record.c.table_id == table_id,
                        store.data_record.c.record_id == record_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise DataFailure(
                    404, DataFailureCode.UNAVAILABLE.value, "当前范围没有对应记录"
                )
            if str(row["version"]) != expected:
                raise DataFailure(
                    409, DataFailureCode.CONFLICT.value, "记录已被更新，请读取当前版本"
                )
            allowed = {str(item["name"]) for item in table["field_definitions"]}
            unknown = sorted(set(body.values) - allowed)
            if unknown:
                raise DataFailure(
                    422,
                    DataFailureCode.INVALID.value,
                    "记录包含未登记字段：" + "、".join(unknown),
                )
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                update(store.data_record)
                .where(
                    store.data_record.c.environment_id == scope["environment"],
                    store.data_record.c.organization_id == scope["organization"],
                    store.data_record.c.table_id == table_id,
                    store.data_record.c.record_id == record_id,
                )
                .values(values=body.values, status=body.status, updated_at=now, version=version)
            )
            self._audit(
                connection,
                context,
                resource_id=str(table["table_id"]),
                event_type="updateDataRecord",
                object_ref=f"data.data_record/{table_id}/{record_id}",
                object_version=version,
                evidence=[record_id, body.status],
            )
            view = self._record_view(
                connection.execute(
                    select(store.data_record).where(
                        store.data_record.c.environment_id == scope["environment"],
                        store.data_record.c.organization_id == scope["organization"],
                        store.data_record.c.table_id == table_id,
                        store.data_record.c.record_id == record_id,
                    )
                )
                .mappings()
                .one()
            )
            self._remember(
                connection,
                context,
                operation="updateDataRecord",
                key=key,
                digest=digest,
                resource_id=table_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def save_structure_candidate(
        self,
        context: TrustedExecutionContext,
        table_id: str,
        body: StructureCandidateInput,
        key: str,
    ) -> StructureCandidateView:
        self._require_action(context, "data_table.write")
        digest = _digest({"table_id": table_id, **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "saveStructureCandidate", key, digest)
            if replay is not None:
                return StructureCandidateView.model_validate(replay)
            table = self._table_row(connection, scope, table_id)
            candidate_id = str(store.new_id())
            now = datetime.now(UTC)
            version = int(table["record_count"]) + 1
            connection.execute(
                store.data_table_candidate.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    candidate_id=candidate_id,
                    table_id=table_id,
                    primary_key=body.primary_key,
                    row_policy=body.row_policy,
                    field_definitions=body.field_definitions,
                    created_at=now,
                    created_by=str(context.initiator_id),
                    version=version,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=str(table["table_id"]),
                event_type="saveStructureCandidate",
                object_ref=f"data.data_table_candidate/{candidate_id}",
                object_version=version,
                evidence=[body.primary_key, body.row_policy],
            )
            view = StructureCandidateView(
                candidate_id=candidate_id,
                table_id=table_id,
                primary_key=body.primary_key,
                row_policy=body.row_policy,
                field_definitions=body.field_definitions,
                created_at=now,
                created_by=str(context.initiator_id),
                version=str(version),
            )
            self._remember(
                connection,
                context,
                operation="saveStructureCandidate",
                key=key,
                digest=digest,
                resource_id=table_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    # 依赖服务恢复

    def recovery_page(
        self, context: TrustedExecutionContext, run_id: str | None
    ) -> RecoveryPage:
        self._require_action(context, "data_recovery.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            runs = (
                connection.execute(
                    text(
                        "SELECT run_id, purpose, status, business_state, created_at "
                        "FROM runtime.run WHERE environment_id=:environment "
                        "AND organization_id=:organization "
                        "AND status IN ('Failed','Unknown','WaitingHuman','Running') "
                        "ORDER BY created_at DESC LIMIT 20"
                    ),
                    scope,
                )
                .mappings()
                .all()
            )
            records = self._recovery_records(connection, scope, run_id)
        return RecoveryPage(
            runs=[
                RecoveryRunView(
                    run_id=str(row["run_id"]),
                    purpose=str(row["purpose"] or "当前 Run 未登记用途"),
                    execution_status=str(row["status"]),
                    business_state=self._business_label(row["business_state"]),
                    started_at=self._time(row["created_at"]),
                )
                for row in runs
            ],
            records=records,
            as_of=datetime.now(UTC),
        )

    @staticmethod
    def _business_label(value: dict[str, object] | None) -> str:
        if value is None:
            return "未登记业务状态"
        for key in ("label", "status"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
        return "已登记业务状态"

    def _recovery_records(
        self, connection: Connection, scope: dict[str, str], run_id: str | None
    ) -> list[RecoveryRecordView]:
        statement = select(store.recovery_record).where(
            store.recovery_record.c.environment_id == scope["environment"],
            store.recovery_record.c.organization_id == scope["organization"],
        )
        if run_id is not None:
            statement = statement.where(store.recovery_record.c.run_id == run_id)
        rows = (
            connection.execute(statement.order_by(store.recovery_record.c.created_at.desc()))
            .mappings()
            .all()
        )
        return [self._recovery_view(row) for row in rows]

    def _recovery_view(self, row: RowMapping) -> RecoveryRecordView:
        decision = RecoveryDecision(str(row["decision"]))
        return RecoveryRecordView(
            recovery_id=str(row["recovery_id"]),
            run_id=str(row["run_id"]),
            task_title=str(row["task_title"]),
            execution_status=str(row["execution_status"]),
            business_status=str(row["business_status"]),
            decision=decision.value,
            decision_label=RECOVERY_LABELS[decision],
            reason=str(row["reason"]),
            checked=bool(row["checked"]),
            created_at=self._time(row["created_at"]),
            created_by=str(row["created_by"]),
        )

    def create_recovery(
        self,
        context: TrustedExecutionContext,
        body: RecoveryCreateInput,
        key: str,
    ) -> RecoveryRecordView:
        self._require_action(context, "data_recovery.write")
        if not body.checked:
            raise DataFailure(
                422,
                "DATA_RECOVERY_CHECK_REQUIRED",
                "保存恢复验证前必须核对原 Run 与业务回执",
            )
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, scope, "createRecoveryRecord", key, digest)
            if replay is not None:
                return RecoveryRecordView.model_validate(replay)
            run = (
                connection.execute(
                    text(
                        "SELECT run_id, purpose, status, business_state FROM runtime.run "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND run_id=:run"
                    ),
                    {**scope, "run": body.run_id},
                )
                .mappings()
                .one_or_none()
            )
            if run is None:
                raise DataFailure(
                    404, DataFailureCode.UNAVAILABLE.value, "当前范围没有对应 Run"
                )
            now = datetime.now(UTC)
            recovery_id = f"REC-{now:%Y%m%d}-{store.new_id().hex[:6].upper()}"
            connection.execute(
                store.recovery_record.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    recovery_id=recovery_id,
                    run_id=body.run_id,
                    task_title=str(run["purpose"] or "当前 Run 未登记用途"),
                    execution_status=str(run["status"]),
                    business_status=self._business_label(run["business_state"]),
                    decision=body.decision.value,
                    reason=body.reason,
                    checked=body.checked,
                    created_at=now,
                    created_by=str(context.initiator_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=str(run["run_id"]),
                event_type="createRecoveryRecord",
                object_ref=f"data.recovery_record/{recovery_id}",
                object_version=1,
                evidence=[body.run_id, body.decision.value],
            )
            view = self._recovery_view(
                connection.execute(
                    select(store.recovery_record).where(
                        store.recovery_record.c.environment_id == scope["environment"],
                        store.recovery_record.c.organization_id == scope["organization"],
                        store.recovery_record.c.recovery_id == recovery_id,
                    )
                )
                .mappings()
                .one()
            )
            self._remember(
                connection,
                context,
                operation="createRecoveryRecord",
                key=key,
                digest=digest,
                resource_id=body.run_id,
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
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :env, true), "
                "set_config('senly.organization_id', :org, true)"
            ),
            {"env": environment, "org": organization},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.source_connection)
            .where(
                store.source_connection.c.environment_id == environment,
                store.source_connection.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        sources = [
            {
                "source_id": "SRC-SALES",
                "name": "门店销售汇总",
                "kind": "REST_API",
                "system": "ERP",
                "owner_name": "赵诚",
                "scope": "广东 12 家门店",
                "frequency": "每小时",
                "watermark_field": "settled_at",
                "key_fields": ["store_id", "sales_date"],
                "license": "ERP 内部数据授权",
                "api_id": "connector/SRC-SALES",
                "credential_ref": "VAULT-DATA-SRC-SALES",
                "schema_version": "v1.6",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-INV",
                "name": "门店库存明细",
                "kind": "REST_API",
                "system": "ERP",
                "owner_name": "陈嘉宁",
                "scope": "广东 12 家门店",
                "frequency": "每 5 分钟",
                "watermark_field": "snapshot_at",
                "key_fields": ["store_id", "product_id", "batch"],
                "license": "ERP 内部数据授权",
                "api_id": "connector/SRC-ERP-INV",
                "credential_ref": "VAULT-DATA-SRC-ERP-INV",
                "schema_version": "v1.4",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-CRM",
                "name": "会员服务工单",
                "kind": "REST_API",
                "system": "CRM",
                "owner_name": "刘欣",
                "scope": "广东运营中心",
                "frequency": "每小时",
                "watermark_field": "updated_at",
                "key_fields": ["ticket_id"],
                "license": "CRM 内部数据授权",
                "api_id": "connector/SRC-CRM",
                "credential_ref": "VAULT-DATA-SRC-CRM",
                "schema_version": "v1.2",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-SUP",
                "name": "供应商资质档案",
                "kind": "DATABASE_API",
                "system": "SRM",
                "owner_name": "张文博",
                "scope": "采购质量中心",
                "frequency": "每天",
                "watermark_field": "updated_at",
                "key_fields": ["supplier_id"],
                "license": "SRM 内部数据授权",
                "api_id": "connector/SRC-SUP",
                "credential_ref": "VAULT-DATA-SRC-SUP",
                "schema_version": "v2.1",
                "status": "PARTIAL_FAILED",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-MDM",
                "name": "组织与门店主数据",
                "kind": "DATABASE_API",
                "system": "MDM",
                "owner_name": "赵诚",
                "scope": "广东运营中心",
                "frequency": "每天",
                "watermark_field": "updated_at",
                "key_fields": ["store_id"],
                "license": "MDM 内部数据授权",
                "api_id": "connector/SRC-MDM",
                "credential_ref": "VAULT-DATA-SRC-MDM",
                "schema_version": "v2.1",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-OMS",
                "name": "订单与退款流水",
                "kind": "REST_API",
                "system": "OMS",
                "owner_name": "刘欣",
                "scope": "广东运营中心",
                "frequency": "每小时",
                "watermark_field": "updated_at",
                "key_fields": ["order_id"],
                "license": "OMS 内部数据授权",
                "api_id": "connector/SRC-OMS",
                "credential_ref": "VAULT-DATA-SRC-OMS",
                "schema_version": "v1.3",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-WMS",
                "name": "在途与履约事件",
                "kind": "EVENT",
                "system": "WMS",
                "owner_name": "陈嘉宁",
                "scope": "广东中心仓",
                "frequency": "事件触发",
                "watermark_field": "event_at",
                "key_fields": ["event_id"],
                "license": "WMS 内部数据授权",
                "api_id": "connector/SRC-WMS",
                "credential_ref": "VAULT-DATA-SRC-WMS",
                "schema_version": "v1.1",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-LMS",
                "name": "岗位学习记录",
                "kind": "REST_API",
                "system": "LMS",
                "owner_name": "周敏",
                "scope": "广东运营中心",
                "frequency": "每天",
                "watermark_field": "updated_at",
                "key_fields": ["learner_id", "course_id"],
                "license": "LMS 内部数据授权",
                "api_id": "connector/SRC-LMS",
                "credential_ref": "VAULT-DATA-SRC-LMS",
                "schema_version": "v1.0",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-KB",
                "name": "运营制度资料",
                "kind": "FILE",
                "system": "KB",
                "owner_name": "周敏",
                "scope": "广东运营中心",
                "frequency": "每天",
                "watermark_field": "updated_at",
                "key_fields": ["document_id"],
                "license": "内部资料使用授权",
                "api_id": "connector/SRC-KB",
                "credential_ref": "VAULT-DATA-SRC-KB",
                "schema_version": "v3.2",
                "status": "NORMAL",
                "validation_state": "PASSED",
                "validated_at": now,
            },
            {
                "source_id": "SRC-FIN",
                "name": "成本与凭证归集",
                "kind": "DATABASE_API",
                "system": "FIN",
                "owner_name": "林悦",
                "scope": "广东运营中心",
                "frequency": "每天",
                "watermark_field": "posted_at",
                "key_fields": ["voucher_id"],
                "license": "FIN 内部数据授权",
                "api_id": "connector/SRC-FIN",
                "credential_ref": "VAULT-DATA-SRC-FIN",
                "schema_version": "v1.2",
                "status": "NORMAL",
                "validation_state": "NOT_RUN",
                "validated_at": None,
            },
        ]
        for _index, item in enumerate(sources):
            connection.execute(
                store.source_connection.insert().values(
                    **scope,
                    last_batch_id=None,
                    read_count=0,
                    rejected_count=0,
                    created_at=now,
                    updated_at=now,
                    version=1,
                    **item,
                )
            )
        connection.execute(
            store.source_quality_rule.insert().values(
                **scope,
                source_id="SRC-INV",
                frequency="每 5 分钟",
                watermark_field="snapshot_at",
                key_fields=["store_id", "product_id", "batch"],
                null_ratio_limit=Decimal("0"),
                duplicate_ratio_limit=Decimal("0"),
                maximum_age_seconds=600,
                deletion_policy="依据源系统删除事件同步",
                updated_at=now,
                updated_by=str(actor_id),
                version=1,
            )
        )
        batches = [
            {
                "batch_id": "BATCH-SALES-1108-1005",
                "source_id": "SRC-SALES",
                "mode": "增量",
                "read_count": 28486,
                "accepted_count": 28486,
                "quarantined_count": 0,
                "deduplicated_count": 0,
                "status": "SUCCEEDED",
                "watermark": "2026-11-08 10:05:00",
                "reason": "按源水位增量接收，计数核对一致",
            },
            {
                "batch_id": "BATCH-INV-1108-1010",
                "source_id": "SRC-INV",
                "mode": "增量",
                "read_count": 64128,
                "accepted_count": 64128,
                "quarantined_count": 0,
                "deduplicated_count": 0,
                "status": "SUCCEEDED",
                "watermark": "2026-11-08 10:10:00",
                "reason": "按源水位增量接收，计数核对一致",
            },
            {
                "batch_id": "BATCH-SUP-1108-0830",
                "source_id": "SRC-SUP",
                "mode": "全量",
                "read_count": 246,
                "accepted_count": 241,
                "quarantined_count": 5,
                "deduplicated_count": 0,
                "status": "PARTIAL",
                "watermark": "2026-11-08 08:30:00",
                "reason": "5 条资质有效期缺失，已隔离并通知责任人",
            },
        ]
        started_at = datetime(2026, 11, 8, 0, 0, tzinfo=UTC)
        for _index, item in enumerate(batches):
            connection.execute(
                store.sync_batch.insert().values(
                    **scope,
                    started_at=started_at,
                    finished_at=started_at,
                    run_id=None,
                    parent_batch_id=None,
                    counts_reconciled=True,
                    version=1,
                    **item,
                )
            )
        connection.execute(
            store.sync_evidence.insert().values(
                **scope,
                evidence_id="BATCH-SUP-1108-0830-E01",
                batch_id="BATCH-SUP-1108-0830",
                ordinal=0,
                rule="资质有效期",
                target="license_expiry",
                expected="非空且晚于当前日期",
                handling="隔离并通知采购质量补充",
                state="已登记",
            )
        )
        connection.execute(
            store.sync_rejection.insert().values(
                **scope,
                rejection_id="REJ-SUP-0830-01",
                batch_id="BATCH-SUP-1108-0830",
                ordinal=0,
                subject="供应商资质档案",
                field="license_expiry",
                handling="补齐有效期后重新接收",
                state="待补充",
            )
        )
        connection.execute(
            store.sync_checkpoint.insert().values(
                **scope,
                source_id="SRC-INV",
                partition_key="default",
                cursor_ref="2026-11-08 10:10:00",
                source_version="v1.4",
                watermark="2026-11-08 10:10:00",
                batch_id="BATCH-INV-1108-1010",
                verified_at=started_at,
                version=1,
            )
        )
        consumers = [
            {
                "consumer_id": "OBJ-STORE",
                "source_id": "SRC-INV",
                "ordinal": 0,
                "name": "门店对象",
                "kind": "对象",
                "revision": "v2.1",
                "owner_name": "赵诚",
                "open_work_ref": None,
                "impact": "字段兼容，按当前版本读取",
            },
            {
                "consumer_id": "METRIC-NET-SALES",
                "source_id": "SRC-SALES",
                "ordinal": 0,
                "name": "净销售额",
                "kind": "指标",
                "revision": "v1.6",
                "owner_name": "李晓晴",
                "open_work_ref": None,
                "impact": "字段兼容，按当前版本读取",
            },
        ]
        for item in consumers:
            connection.execute(store.data_consumer.insert().values(**scope, **item))
        connection.execute(
            store.structure_change.insert().values(
                **scope,
                change_id="CHG-SUP-1108-01",
                source_id="SRC-SUP",
                ordinal=0,
                field="license_expiry",
                change="新增资质有效期字段",
                compatibility="向后兼容",
                impact="5 条记录有效期缺失",
                batch_id="BATCH-SUP-1108-0830",
                status="已完成兼容",
            )
        )
        field_definitions = [
            {"name": "report_id", "type": "string", "required": True, "description": "记录编号"},
            {"name": "store_id", "type": "string", "required": True, "description": "门店"},
            {"name": "report_date", "type": "date", "required": True, "description": "日期"},
            {"name": "net_sales", "type": "number", "required": True, "description": "净销售额"},
            {"name": "status", "type": "string", "required": True, "description": "状态"},
        ]
        connection.execute(
            store.data_table.insert().values(
                **scope,
                table_id="DB-STORE-REPORT",
                name="门店日报",
                owner_name="李晓晴",
                scope="广东 12 家门店",
                source_id="SRC-SALES",
                version="v1.0",
                primary_key="report_id",
                row_policy="record.organization = user.organization",
                field_definitions=field_definitions,
                record_count=3,
                created_at=now,
                updated_at=now,
            )
        )
        records = [
            {
                "record_id": "REP-2400",
                "values": {
                    "report_id": "REP-2400",
                    "store_id": "GZ-TH-0248",
                    "report_date": "2026-11-07",
                    "net_sales": "86420",
                    "status": "待复核",
                },
            },
            {
                "record_id": "REP-2401",
                "values": {
                    "report_id": "REP-2401",
                    "store_id": "GZ-YX-0186",
                    "report_date": "2026-11-07",
                    "net_sales": "74680",
                    "status": "待复核",
                },
            },
            {
                "record_id": "REP-2402",
                "values": {
                    "report_id": "REP-2402",
                    "store_id": "FS-CC-0032",
                    "report_date": "2026-11-07",
                    "net_sales": "62180",
                    "status": "待复核",
                },
            },
        ]
        for item in records:
            connection.execute(
                store.data_record.insert().values(
                    **scope,
                    table_id="DB-STORE-REPORT",
                    status="待复核",
                    source_version="v1.0",
                    created_at=now,
                    updated_at=now,
                    version=1,
                    **item,
                )
            )
        connection.execute(
            store.data_relation.insert().values(
                **scope,
                relation_id="REL-STORE-SALES",
                ordinal=0,
                subject_label="ERP 经营数据",
                relation_label="供给",
                object_label="门店数据表",
                subject_id="SRC-SALES",
                object_id="DB-STORE-REPORT",
                cardinality="1:N",
                constraint_text="按当前发布版本与授权范围读取",
                impact="经营日报消费",
            )
        )
