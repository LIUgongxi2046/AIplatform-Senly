from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from .results import RunScope, set_scope


@dataclass(frozen=True)
class Delivery:
    scope: RunScope
    event_id: UUID
    aggregate_id: UUID
    aggregate_version: int
    result_ref: UUID
    owner: UUID
    fence: int


class OutboxRelay:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def claim(self, scope: RunScope, owner: UUID, lease_seconds: int) -> Delivery | None:
        if lease_seconds <= 0:
            raise ValueError("投递租约期限无效")
        with self.engine.begin() as connection:
            set_scope(connection, scope)
            row = (
                connection.execute(
                    text(
                        "SELECT o.*, COALESCE(r.run_id,s.run_id) AS run_id FROM runtime.outbox o "
                        "LEFT JOIN runtime.result r "
                        "ON r.environment_id=o.environment_id "
                        "AND r.organization_id=o.organization_id "
                        "AND r.result_ref=o.payload_ref LEFT JOIN runtime.stream_event s "
                        "ON s.environment_id=o.environment_id "
                        "AND s.organization_id=o.organization_id "
                        "AND s.event_id=o.payload_ref WHERE o.environment_id=:environment_id "
                        "AND o.organization_id=:organization_id "
                        "AND COALESCE(r.run_id,s.run_id)=:run_id "
                        "AND o.delivered_at IS NULL AND (o.delivery_until IS NULL "
                        "OR o.delivery_until<=statement_timestamp()) "
                        "ORDER BY o.created_at,o.event_id FOR UPDATE OF o SKIP LOCKED LIMIT 1"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            fence = connection.execute(
                text(
                    "UPDATE runtime.outbox SET delivery_owner=:owner, delivery_until="
                    "statement_timestamp()+make_interval(secs=>:seconds), "
                    "delivery_fence=delivery_fence+1 WHERE event_id=:event_id "
                    "RETURNING delivery_fence"
                ),
                {"owner": owner, "seconds": lease_seconds, "event_id": row["event_id"]},
            ).scalar_one()
            return Delivery(
                scope,
                row["event_id"],
                row["aggregate_id"],
                row["aggregate_version"],
                row["payload_ref"],
                owner,
                fence,
            )

    def acknowledge(self, delivery: Delivery) -> None:
        with self.engine.begin() as connection:
            set_scope(connection, delivery.scope)
            changed = connection.execute(
                text(
                    "UPDATE runtime.outbox SET delivered_at=statement_timestamp(), "
                    "delivery_owner=NULL,delivery_until=NULL WHERE event_id=:event_id "
                    "AND environment_id=:environment_id AND organization_id=:organization_id "
                    "AND delivery_owner=:owner AND delivery_fence=:fence "
                    "AND delivery_until>statement_timestamp() AND delivered_at IS NULL "
                    "RETURNING event_id"
                ),
                {
                    **delivery.scope.parameters(),
                    "event_id": delivery.event_id,
                    "owner": delivery.owner,
                    "fence": delivery.fence,
                },
            ).scalar_one_or_none()
            if changed is None:
                raise ValueError("投递确认资格已经失效")

    def deliver_once(self, delivery: Delivery, receiver: Callable[[Delivery], None]) -> None:
        # 接收方处理与发送方确认各自提交，确认丢失后使用相同event_id。
        receiver(delivery)
        self.acknowledge(delivery)


class InboxProjection:
    def __init__(self, engine: Engine, consumer: str) -> None:
        if not 1 <= len(consumer) <= 100:
            raise ValueError("事件消费者名称无效")
        self.engine = engine
        self.consumer = consumer

    def consume(self, delivery: Delivery) -> bool:
        with self.engine.begin() as connection:
            scope = delivery.scope
            set_scope(connection, scope)
            values = {
                **scope.parameters(),
                "consumer": self.consumer,
                "event_id": delivery.event_id,
            }
            inserted = connection.execute(
                text(
                    "INSERT INTO runtime.inbox(environment_id,organization_id,consumer,event_id) "
                    "VALUES(:environment_id,:organization_id,:consumer,:event_id) "
                    "ON CONFLICT DO NOTHING RETURNING event_id"
                ),
                values,
            ).scalar_one_or_none()
            if inserted is None:
                return False
            resource_ref = delivery.result_ref
            object_id = delivery.aggregate_id
            resource_version = delivery.aggregate_version
            stored_event = connection.execute(
                text(
                    "SELECT event FROM runtime.stream_event WHERE event_id=:event_id "
                    "AND environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id"
                ),
                {**scope.parameters(), "event_id": delivery.result_ref},
            ).scalar_one_or_none()
            if stored_event is not None:
                data = stored_event["data"]
                if data["kind"] != "resource_changed":
                    return True
                resource_ref = UUID(data["result_ref"])
                object_id = UUID(data["object_id"])
                resource_version = int(data["version"])
            result = (
                connection.execute(
                    text(
                        "SELECT * FROM runtime.result WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND result_ref=:result_ref"
                    ),
                    {**scope.parameters(), "result_ref": resource_ref},
                )
                .mappings()
                .one_or_none()
            )
            if result is None or result["object_id"] != object_id:
                raise ValueError("事件结果与当前Run资源不一致")
            if result["version"] != resource_version:
                raise ValueError("事件版本与不可变结果不一致")
            values.update(
                resource_type=result["resource_type"],
                object_id=result["object_id"],
                version=result["version"],
                result_ref=resource_ref,
            )
            current = (
                connection.execute(
                    text(
                        "SELECT version,result_ref FROM runtime.consumer_projection "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id "
                        "AND consumer=:consumer AND run_id=:run_id "
                        "AND resource_type=:resource_type AND object_id=:object_id FOR UPDATE"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if current is not None and current["version"] >= result["version"]:
                if (
                    current["version"] == result["version"]
                    and current["result_ref"] != resource_ref
                ):
                    raise ValueError("相同资源版本包含不同结果")
                return False
            changed = connection.execute(
                text(
                    "INSERT INTO runtime.consumer_projection(environment_id,organization_id,"
                    "consumer,run_id,resource_type,object_id,version,result_ref) "
                    "VALUES(:environment_id,:organization_id,:consumer,:run_id,:resource_type,"
                    ":object_id,:version,:result_ref) ON CONFLICT(environment_id,organization_id,"
                    "consumer,run_id,resource_type,object_id) "
                    "DO UPDATE SET version=EXCLUDED.version,result_ref=EXCLUDED.result_ref "
                    "WHERE consumer_projection.version<EXCLUDED.version RETURNING version"
                ),
                values,
            ).scalar_one_or_none()
            return changed is not None
