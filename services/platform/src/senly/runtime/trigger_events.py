from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.models import CreateRunRequest
from senly.contracts.workflow_models import WorkflowLabel
from senly.contracts.workflow_trigger_models import WorkflowPlugin
from senly.identity.models import TrustedExecutionContext

from .results import RunScope


class TriggerPublication(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    trigger_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    node_key: Annotated[str, Field(min_length=9, max_length=128, pattern="^trigger-")]
    source_system_id: UUID
    executor_id: UUID
    event_schema_ref: Annotated[str, Field(min_length=1, max_length=256)]


class TriggerEventData(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    trigger_id: UUID
    trigger_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_system_id: UUID
    external_event_id: Annotated[str, Field(min_length=1, max_length=256)]
    source_object_id: Annotated[str, Field(min_length=1, max_length=256)]
    source_object_version: Annotated[str, Field(min_length=1, max_length=256)]
    payload: dict[str, JsonValue]


class WebhookEvent(TriggerEventData):
    nonce: Annotated[str, Field(min_length=16, max_length=128)]
    sent_at: AwareDatetime


class PluginEvent(WebhookEvent):
    plugin: WorkflowPlugin
    event: WorkflowLabel


class CronInputTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, JsonValue], Field(max_length=100)]


class CronTriggerEvent(TriggerEventData):
    scheduled_at: AwareDatetime
    window_ends_at: AwareDatetime
    input_template: CronInputTemplate


class TriggerRunEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    event_id: UUID
    run_id: UUID
    application_id: UUID
    manifest_id: UUID
    initiator_id: UUID
    purpose: str
    publication: TriggerPublication
    event: PluginEvent | WebhookEvent | CronTriggerEvent
    received_at: AwareDatetime


def read_trigger_event(
    connection: Connection, environment_id: UUID, organization_id: UUID, event_id: UUID,
) -> TriggerRunEvent:
    document = connection.scalar(text("""
        SELECT document FROM runtime.trigger_event
        WHERE environment_id=:environment AND organization_id=:organization AND event_id=:event
    """), {"environment": environment_id, "organization": organization_id, "event": event_id})
    if document is None:
        raise PermissionError("当前范围没有已认证的原触发事件")
    return TriggerRunEvent.model_validate(document)


def authenticated_trigger_event(
    connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
    publication: TriggerPublication | None,
) -> TriggerRunEvent:
    event_id = request.input.source_event_id
    if event_id is None or publication is None:
        raise PermissionError("原触发事件只能由已认证来源创建 Run")
    if any(item is not None for item in (
        request.session_id, request.parent_run_id, request.resumed_from_run_id,
        request.context_grant_id,
    )):
        raise PermissionError("触发 Run 输入只能使用原事件回执")
    event = read_trigger_event(
        connection, context.environment_id, context.organization_id, event_id,
    )
    if isinstance(event.event, CronTriggerEvent):
        if event.event.input_template.model_dump() != request.input.model_dump(
            exclude={"source_event_id"},
        ):
            raise PermissionError("定时触发 Run 输入必须与批准的模板一致")
    elif request.input.text or request.input.resource_ids or request.input.variables:
        raise PermissionError("Webhook Run 输入只能使用原事件回执")
    if (
        event.event_id, event.application_id, event.manifest_id, event.initiator_id, event.purpose,
        event.publication, context.resource_id, context.action, context.executor_id,
    ) != (
        event_id, request.application_id, request.manifest_id, context.initiator_id,
        request.purpose, publication, request.application_id, "application.run",
        publication.executor_id,
    ) or (
        event.event.trigger_id, event.event.trigger_revision, event.event.source_system_id,
    ) != (publication.trigger_id, publication.revision, publication.source_system_id):
        raise PermissionError("已认证事件与原发布或执行身份不一致")
    return event


def trigger_workflow_variables(
    variables: dict[str, JsonValue], receipt: TriggerRunEvent | None,
) -> dict[str, JsonValue]:
    if receipt is not None and isinstance(receipt.event, WebhookEvent):
        return receipt.event.payload
    return variables


def read_run_trigger_event(
    connection: Connection, scope: RunScope, event_id: UUID,
    application_id: UUID, manifest_id: UUID, initiator_id: UUID, purpose: str,
    trigger: TriggerPublication,
) -> TriggerRunEvent:
    event = read_trigger_event(connection, scope.environment_id, scope.organization_id, event_id)
    if (
        event.application_id, event.manifest_id, event.initiator_id, event.purpose,
        event.publication,
    ) != (application_id, manifest_id, initiator_id, purpose, trigger) or (
        event.event.trigger_id, event.event.trigger_revision, event.event.source_system_id,
    ) != (trigger.trigger_id, trigger.revision, trigger.source_system_id):
        raise PermissionError("触发事件与原发布或来源不一致")
    if event.run_id != scope.run_id:
        linked = connection.scalar(text("""
            SELECT true FROM runtime.run child JOIN runtime.command c
              ON c.environment_id=child.environment_id AND c.organization_id=child.organization_id
              AND c.run_id=child.resumed_from_run_id AND c.operation_id='continueRun'
            WHERE child.environment_id=:environment_id AND child.organization_id=:organization_id
              AND child.run_id=:run_id AND c.result->>'run_id'=:child
              AND c.result->>'trigger_event_id'=:event AND c.result->>'trigger_event_run_id'=:root
        """), {
            **scope.parameters(), "child": str(scope.run_id),
            "event": str(event_id), "root": str(event.run_id),
        })
        if linked is not True:
            raise PermissionError("当前 Run 未登记原触发事件的继续执行关联")
    return event


def lock_trigger_state(
    connection: Connection, environment_id: UUID, organization_id: UUID, application_id: UUID,
    node_key: str,
) -> None:
    key = f"trigger:{environment_id}:{organization_id}:{application_id}:{node_key}"
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key})


def trigger_enabled(
    connection: Connection, environment_id: UUID, organization_id: UUID, application_id: UUID,
    node_key: str, *, at: datetime | None = None,
) -> bool:
    enabled = connection.scalar(text("""
        SELECT (result->>'enabled')::boolean FROM runtime.command
        WHERE environment_id=:environment AND organization_id=:organization
          AND operation_id='setTriggerState' AND result->>'application_id'=:application
          AND result->>'node_key'=:node_key
          AND created_at <= COALESCE(CAST(:at AS timestamptz), clock_timestamp())
        ORDER BY created_at DESC, principal_id DESC, client_key DESC LIMIT 1
    """), {
        "environment": environment_id, "organization": organization_id,
        "application": str(application_id), "node_key": node_key, "at": at,
    })
    return enabled is not False
