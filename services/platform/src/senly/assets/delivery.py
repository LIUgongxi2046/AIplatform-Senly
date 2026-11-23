from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import insert, select, text, update
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.asset_models import (
    AssetDeliverInput,
    AssetDeliveryReceipt,
    AssetReceiveInput,
    ResultState,
    Status1,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import PageBinding
from senly.runtime.service import request_digest

from . import tables
from .errors import AssetFailure

type DeliverAuthority = Callable[[TrustedExecutionContext, UUID], TrustedExecutionContext]

ORIGIN_ACTIONS = {
    "SKILL": "skill.deliver",
    "CONTEXT_PROFILE": "context_profile.deliver",
    "ARTIFACT": "artifact.deliver",
}

DELIVERY_ACTIONS = frozenset(ORIGIN_ACTIONS.values()) | {
    "asset_delivery.read",
    "asset_delivery.receive",
}

RECEIPT_COLUMNS = (
    "environment_id",
    "organization_id",
    "delivery_id",
    "origin_kind",
    "origin_resource_id",
    "origin_revision",
    "artifact_id",
    "artifact_version",
    "run_id",
    "receiver_id",
    "purpose",
    "status",
    "result_state",
    "source_receipt_ref",
    "delivered_at",
    "received_at",
    "received_by",
    "decision_ref",
    "evidence_refs",
    "result_ref",
    "error",
)


def parameters(context: TrustedExecutionContext) -> dict[str, UUID]:
    return {
        "environment_id": context.environment_id,
        "organization_id": context.organization_id,
    }


def scope(connection: Connection, context: TrustedExecutionContext) -> None:
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id', :environment_id, true), "
            "set_config('senly.organization_id', :organization_id, true), "
            "set_config('TimeZone', 'UTC', true)"
        ),
        {key: str(value) for key, value in parameters(context).items()},
    )


def require_authority(context: TrustedExecutionContext, resource: UUID, action: str) -> None:
    if context.resource_id != resource or context.action != action:
        raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "当前授权与交付资源及操作不一致")


class DeliveryService:
    def __init__(
        self,
        engine: Engine,
        schemas: SchemaRegistry,
        deliver_authority: DeliverAuthority,
    ) -> None:
        self.engine = engine
        self.schemas = schemas
        self.deliver_authority = deliver_authority

    def _row(
        self, connection: Connection, context: TrustedExecutionContext, delivery_id: UUID
    ) -> RowMapping:
        row = (
            connection.execute(
                select(tables.delivery).where(
                    tables.delivery.c.environment_id == context.environment_id,
                    tables.delivery.c.organization_id == context.organization_id,
                    tables.delivery.c.delivery_id == delivery_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AssetFailure(404, "ASSET_DELIVERY_UNAVAILABLE", "当前范围没有对应交付记录")
        return row

    def _receipt(
        self, connection: Connection, context: TrustedExecutionContext, delivery_id: UUID
    ) -> AssetDeliveryReceipt:
        row = self._row(connection, context, delivery_id)
        values = {name: row[name] for name in RECEIPT_COLUMNS}
        values["origin_revision"] = str(row["origin_revision"])
        values["artifact_version"] = str(row["artifact_version"])
        return AssetDeliveryReceipt.model_validate(values)

    def _command(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        body: dict[str, Any],
    ) -> tuple[str, UUID | None]:
        if not 1 <= len(key) <= 128:
            raise AssetFailure(422, "INVALID_ASSET_INPUT", "请求标识长度需要在1至128之间")
        digest = request_digest({"purpose": context.purpose, "body": body})
        lock = [*map(str, parameters(context).values()), str(context.executor_id), operation, key]
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": "|".join(lock)},
        )
        existing = (
            connection.execute(
                select(tables.command).where(
                    tables.command.c.environment_id == context.environment_id,
                    tables.command.c.organization_id == context.organization_id,
                    tables.command.c.principal_id == context.executor_id,
                    tables.command.c.operation == operation,
                    tables.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is None:
            return digest, None
        if existing["request_digest"] != digest:
            raise AssetFailure(409, "IDEMPOTENCY_CONFLICT", "原请求标识对应不同内容")
        return digest, existing["resource_id"]

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
        delivery_id: UUID,
    ) -> None:
        connection.execute(
            insert(tables.command).values(
                **parameters(context),
                principal_id=context.executor_id,
                operation=operation,
                idempotency_key=key,
                request_digest=digest,
                resource_id=delivery_id,
                created_at=datetime.now(UTC),
            )
        )

    def deliver(
        self,
        context: TrustedExecutionContext,
        origin_id: UUID,
        body: AssetDeliverInput,
        key: str,
    ) -> AssetDeliveryReceipt:
        if context.action not in DELIVERY_ACTIONS:
            raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "当前动作没有登记为交付操作")
        require_authority(context, origin_id, context.action)
        expected_kind = next(
            kind for kind, action in ORIGIN_ACTIONS.items() if action == context.action
        )
        if body.purpose != context.purpose:
            raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "交付用途与当前授权用途不一致")
        artifact = self.deliver_authority(context, body.artifact_id)
        if artifact.resource_id != body.artifact_id:
            raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "当前主体不能读取待交付成果")
        with self.engine.begin() as connection:
            scope(connection, context)
            digest, original = self._command(
                connection,
                context,
                "asset_delivery.deliver",
                key,
                {**body.model_dump(mode="json"), "origin_id": str(origin_id)},
            )
            if original is not None:
                return self._receipt(connection, context, original)
            revision = (
                connection.execute(
                    select(tables.revision).where(
                        tables.revision.c.environment_id == context.environment_id,
                        tables.revision.c.organization_id == context.organization_id,
                        tables.revision.c.asset_revision_id == origin_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if revision is None:
                raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
            if revision["kind"] != expected_kind:
                raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "交付权限与资产类别不一致")
            if revision["status"] != "Published":
                raise AssetFailure(409, "ASSET_NOT_PUBLISHED", "只有已发布版本可以交付")
            if str(revision["revision"]) != body.revision:
                raise AssetFailure(409, "ASSET_REVISION_CHANGED", "交付版本与当前资产版本不一致")
            delivery_id = uuid4()
            now = datetime.now(UTC)
            source_ref = f"senly:asset-revision:{origin_id}:{body.revision}"
            receipt = AssetDeliveryReceipt(
                **parameters(context),
                delivery_id=delivery_id,
                origin_kind=revision["kind"],
                origin_resource_id=origin_id,
                origin_revision=str(revision["revision"]),
                artifact_id=body.artifact_id,
                artifact_version=body.version,
                run_id=body.run_id,
                receiver_id=body.receiver_id,
                purpose=body.purpose,
                status=Status1.Delivered,
                result_state=ResultState.Known,
                source_receipt_ref=source_ref,
                delivered_at=now,
                received_at=None,
                received_by=None,
                decision_ref=None,
                evidence_refs=[],
                result_ref=source_ref,
                error=None,
            )
            values = receipt.model_dump(mode="python")
            values["origin_revision"] = int(values["origin_revision"])
            values["artifact_version"] = int(values["artifact_version"])
            values["evidence_refs"] = [ref.model_dump(mode="json") for ref in receipt.evidence_refs]
            values["error"] = None
            values["reason"] = None
            values["created_at"] = now
            values["created_by"] = context.executor_id
            values["version"] = 1
            connection.execute(insert(tables.delivery).values(**values))
            self._remember(connection, context, "asset_delivery.deliver", key, digest, delivery_id)
            return receipt

    def receive(
        self,
        context: TrustedExecutionContext,
        delivery_id: UUID,
        body: AssetReceiveInput,
        key: str,
    ) -> AssetDeliveryReceipt:
        require_authority(context, delivery_id, "asset_delivery.receive")
        if body.delivery_id != delivery_id or body.receiver_id != context.executor_id:
            raise AssetFailure(
                403, "ASSET_AUTHORITY_DENIED", "接收人与当前执行主体或交付记录不一致"
            )
        with self.engine.begin() as connection:
            scope(connection, context)
            digest, original = self._command(
                connection,
                context,
                "asset_delivery.receive",
                key,
                {**body.model_dump(mode="json"), "delivery_id": str(delivery_id)},
            )
            if original is not None:
                return self._receipt(connection, context, original)
            current = self._row(connection, context, delivery_id)
            if current["status"] != "Delivered":
                raise AssetFailure(409, "ASSET_DELIVERY_STATE", "交付记录不在待接收状态")
            if body.revision != str(current["origin_revision"]):
                raise AssetFailure(409, "ASSET_DELIVERY_CHANGED", "接收版本与交付版本不一致")
            now = datetime.now(UTC)
            decision_ref = uuid4()
            status = "Received" if body.decision.value == "ACCEPT" else "Rejected"
            changed = connection.execute(
                update(tables.delivery)
                .where(
                    tables.delivery.c.environment_id == context.environment_id,
                    tables.delivery.c.organization_id == context.organization_id,
                    tables.delivery.c.delivery_id == delivery_id,
                    tables.delivery.c.status == "Delivered",
                    tables.delivery.c.version == current["version"],
                )
                .values(
                    status=status,
                    result_state="Known",
                    received_at=now,
                    received_by=context.executor_id,
                    decision_ref=decision_ref,
                    evidence_refs=[ref.model_dump(mode="json") for ref in body.evidence_refs],
                    reason=body.reason,
                    version=current["version"] + 1,
                )
            )
            if changed.rowcount != 1:
                raise AssetFailure(409, "ASSET_DELIVERY_STATE", "交付记录已被其他接收动作更新")
            self._remember(connection, context, "asset_delivery.receive", key, digest, delivery_id)
            return self._receipt(connection, context, delivery_id)

    def get(self, context: TrustedExecutionContext, delivery_id: UUID) -> AssetDeliveryReceipt:
        require_authority(context, delivery_id, "asset_delivery.read")
        with self.engine.begin() as connection:
            scope(connection, context)
            return self._receipt(connection, context, delivery_id)

    def list_rows(
        self,
        context: TrustedExecutionContext,
        filters: dict[str, Any],
        limit: int,
        as_of: datetime,
        page: PageBinding | None,
    ) -> list[RowMapping]:
        require_authority(context, context.organization_id, "asset_delivery.read")
        query = select(tables.delivery).where(
            tables.delivery.c.environment_id == context.environment_id,
            tables.delivery.c.organization_id == context.organization_id,
            tables.delivery.c.created_at <= as_of,
        )
        for name, value in filters.items():
            if value is not None:
                query = query.where(tables.delivery.c[name] == value)
        if page is not None:
            query = query.where(
                (tables.delivery.c.created_at < page.created_at)
                | (
                    (tables.delivery.c.created_at == page.created_at)
                    & (tables.delivery.c.delivery_id < page.run_id)
                )
            )
        query = query.order_by(
            tables.delivery.c.created_at.desc(), tables.delivery.c.delivery_id.desc()
        ).limit(limit + 1)
        with self.engine.begin() as connection:
            scope(connection, context)
            return list(connection.execute(query).mappings())
