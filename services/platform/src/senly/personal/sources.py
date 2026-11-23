from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.models import EventData3, EventType, StreamEvent
from senly.contracts.personal_models import NotificationEventType, NotificationSourceKind
from senly.contracts.runtime_models import StepResult, WaitResult
from senly.identity.models import TrustedExecutionContext


@dataclass(frozen=True)
class NotificationSource:
    event_id: UUID
    receiver_id: UUID
    kind: NotificationSourceKind
    resource_id: UUID
    resource_version: str
    run_id: UUID | None
    event_type: NotificationEventType
    occurred_at: datetime
    title: str


def runtime_wait_sources(
    connection: Connection, context: TrustedExecutionContext, event_id: UUID, receiver_id: UUID
) -> tuple[NotificationSource, ...]:
    row = connection.execute(
        text(
            "SELECT o.aggregate_id,o.aggregate_version,o.event_type,e.event "
            "FROM runtime.outbox o JOIN runtime.stream_event e "
            "ON e.environment_id=o.environment_id AND e.organization_id=o.organization_id "
            "AND e.event_id=o.payload_ref AND e.run_id=o.aggregate_id "
            "WHERE o.environment_id=:environment AND o.organization_id=:organization "
            "AND o.event_id=:event AND e.expires_at>statement_timestamp()"
        ),
        {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "event": event_id,
        },
    ).mappings().one_or_none()
    if row is None:
        raise LookupError("当前范围没有可读取的原运行事件")
    event = StreamEvent.model_validate(row["event"])
    if (
        event.event_id != event_id
        or (event.environment_id, event.organization_id)
        != (context.environment_id, context.organization_id)
        or event.event_type != EventType.step_waiting
        or row["event_type"] != event.event_type.value
        or event.run_id != row["aggregate_id"]
        or int(event.aggregate_version) != row["aggregate_version"]
        or not isinstance(event.data, EventData3)
        or event.data.resource_type.value != "step"
    ):
        raise ValueError("运行事件与步骤等待来源不一致")
    result = connection.execute(
        text(
            "SELECT content,object_id,version,schema_id FROM runtime.result "
            "WHERE environment_id=:environment AND organization_id=:organization "
            "AND run_id=:run AND result_ref=:result AND resource_type='step'"
        ),
        {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "run": event.run_id,
            "result": UUID(event.data.result_ref),
        },
    ).mappings().one_or_none()
    if result is None:
        raise LookupError("原步骤结果不可读取")
    if (
        result["schema_id"] != "urn:senly:lld:runtime:1.0.0#/$defs/StepResult"
        or result["object_id"] != event.data.object_id
        or str(result["version"]) != event.data.version
    ):
        raise ValueError("原步骤结果与事件引用不一致")
    step = StepResult.model_validate(result["content"])
    if (
        (step.environment_id, step.organization_id, step.run_id, step.step_id, step.version)
        != (
            context.environment_id, context.organization_id, event.run_id,
            event.data.object_id, event.data.version,
        )
    ):
        raise ValueError("原步骤结果超出事件范围")
    sources: list[NotificationSource] = []
    for wait in step.blockers:
        if wait.kind.value != "HUMAN" or wait.status.value != "Pending":
            continue
        if wait.responsible_principal_id != receiver_id:
            continue
        current = connection.execute(
            text(
                "SELECT version,status,document FROM runtime.wait "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND run_id=:run AND step_id=:step AND wait_id=:wait"
            ),
            {
                "environment": context.environment_id, "organization": context.organization_id,
                "run": event.run_id, "step": step.step_id, "wait": wait.wait_id,
            },
        ).mappings().one_or_none()
        if (
            current is None
            or current["status"] != "Pending"
            or str(current["version"]) != wait.version
            or WaitResult.model_validate(current["document"]) != wait
        ):
            raise ValueError("原等待已发生变化")
        sources.append(NotificationSource(
            event_id=event_id, receiver_id=receiver_id,
            kind=NotificationSourceKind.WAIT, resource_id=wait.wait_id,
            resource_version=wait.version, run_id=event.run_id,
            event_type=NotificationEventType.HUMAN_REQUIRED,
            occurred_at=event.occurred_at, title="任务需要人工处理",
        ))
    if not sources:
        raise ValueError("事件没有可通知的人工等待")
    return tuple(sources)


def case_handoff_sources(
    connection: Connection, context: TrustedExecutionContext, event_id: UUID
) -> tuple[NotificationSource, ...]:
    rows = connection.execute(
        text(
            "SELECT e.event_id,e.case_id,e.case_version,e.event_type,e.created_at,n.recipient_id,"
            "h.receiver_id,h.status AS handoff_status "
            "FROM cases.business_event e JOIN cases.notification_outbox n "
            "ON n.environment_id=e.environment_id AND n.organization_id=e.organization_id "
            "AND n.event_id=e.event_id AND n.case_id=e.case_id "
            "JOIN cases.handoff h ON h.environment_id=e.environment_id "
            "AND h.organization_id=e.organization_id AND h.case_id=e.case_id "
            "AND h.handoff_id=e.handoff_id "
            "WHERE e.environment_id=:environment AND e.organization_id=:organization "
            "AND e.event_id=:event ORDER BY n.recipient_id"
        ),
        {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "event": event_id,
        },
    ).mappings().all()
    if not rows:
        raise LookupError("当前范围没有可读取的原事项通知事件")
    event_types = {
        "createHandoff": NotificationEventType.HUMAN_REQUIRED,
        "acceptHandoff": NotificationEventType.HANDOFF_RECEIVED,
        "returnHandoff": NotificationEventType.HANDOFF_RETURNED,
    }
    if rows[0]["event_type"] not in event_types:
        raise ValueError("当前事项事件没有批准的通知类型")
    sources = tuple(
        NotificationSource(
            event_id=event_id, receiver_id=row["recipient_id"], kind=NotificationSourceKind.CASE,
            resource_id=row["case_id"], resource_version=str(row["case_version"]), run_id=None,
            event_type=event_types[row["event_type"]], occurred_at=row["created_at"],
            title="事项交接状态已更新",
        )
        for row in rows
        if row["event_type"] != "createHandoff"
        or (
            row["recipient_id"] == row["receiver_id"]
            and row["handoff_status"] == "AwaitingReceipt"
        )
    )
    if not sources:
        raise ValueError("交接事件没有当前有效的通知接收人")
    return sources
