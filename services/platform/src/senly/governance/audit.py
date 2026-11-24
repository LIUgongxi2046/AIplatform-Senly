import hashlib
from datetime import UTC, datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.governance_models import AuditEventView, EvidenceRef, IntegrityState, Outcome
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext

AUDIT_SCHEMA = "urn:senly:lld:governance:1.0.0#/$defs/AuditEventView"


class AuditConflict(ValueError):
    status_code = 409
    code = "AUDIT_EVENT_CONFLICT"


class AuditNotFound(LookupError):
    status_code = 404
    code = "AUDIT_EVENT_UNAVAILABLE"


class AuditEventDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    event_id: UUID
    resource_id: UUID
    event_type: Annotated[str, Field(min_length=1, max_length=4000)]
    run_id: UUID | None
    step_id: UUID | None
    trace_id: Annotated[str | None, Field(pattern="^[a-f0-9]{32}$")]
    span_id: Annotated[str | None, Field(pattern="^[a-f0-9]{16}$")]
    parent_span_id: Annotated[str | None, Field(pattern="^[a-f0-9]{16}$")]
    occurred_at: AwareDatetime
    object_ref: Annotated[str, Field(min_length=1, max_length=4000)]
    object_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    outcome: Outcome
    evidence_refs: list[EvidenceRef]
    retention_policy_id: UUID
    correction_of: UUID | None
    correction_reason: Annotated[str | None, Field(min_length=1)]
    integrity_state: IntegrityState

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        if self.step_id is not None and self.run_id is None:
            raise ValueError("步骤审计需要所属Run")
        evidence = [item.root for item in self.evidence_refs]
        if len(evidence) != len(set(evidence)):
            raise ValueError("审计依据不能重复")
        if (self.correction_of is None) != (self.correction_reason is None):
            raise ValueError("审计更正需要原事件及更正原因")
        if self.correction_of is not None and (
            not self.evidence_refs or self.correction_of == self.event_id
        ):
            raise ValueError("审计更正需要独立原事件及依据")
        return self


class AuditStore:
    def __init__(self, schemas: SchemaRegistry) -> None:
        schemas.require_schema_references([AUDIT_SCHEMA])
        self.schemas = schemas

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, UUID]:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )
        return {"environment": context.environment_id, "organization": context.organization_id}

    def _decode(self, row: RowMapping) -> AuditEventView:
        document = dict(row)
        document.pop("request_hash")
        document.pop("object_hash")
        for name in ("version", "sequence", "object_version"):
            document[name] = str(document[name])
        event = AuditEventView.model_validate(document)
        self.schemas.validate_reference(AUDIT_SCHEMA, event.model_dump(mode="json"))
        return event

    def get(
        self, connection: Connection, context: TrustedExecutionContext, event_id: UUID
    ) -> AuditEventView:
        scope = self._scope(connection, context)
        row = (
            connection.execute(
                text(
                    "SELECT * FROM governance.audit_event WHERE environment_id=:environment "
                    "AND organization_id=:organization AND event_id=:event"
                ),
                {**scope, "event": event_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AuditNotFound("当前范围没有对应审计事件")
        return self._decode(row)

    def list_run(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        run_id: UUID,
        as_of: datetime,
        limit: int,
        before: tuple[datetime, UUID] | None,
        *,
        step_id: UUID | None = None,
        span_id: str | None = None,
    ) -> list[AuditEventView]:
        if context.resource_id != run_id or context.action != "audit.read":
            raise PermissionError("当前授权不包含原任务审计记录")
        scope = self._scope(connection, context)
        position = ""
        parameters = {
            **scope, "run": run_id, "as_of": as_of, "limit": limit,
            "step": step_id, "span": span_id,
        }
        if before is not None:
            position = "AND (occurred_at,event_id)<(:before_at,:before_id) "
            parameters.update(before_at=before[0], before_id=before[1])
        rows = connection.execute(
            text(
                "SELECT * FROM governance.audit_event WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run AND created_at<=:as_of "
                "AND (CAST(:step AS uuid) IS NULL OR step_id=:step) "
                "AND (CAST(:span AS text) IS NULL OR span_id=:span) "
                f"{position}ORDER BY occurred_at DESC,event_id DESC LIMIT :limit"
            ),
            parameters,
        ).mappings()
        return [self._decode(row) for row in rows]

    def append(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        draft: AuditEventDraft,
    ) -> AuditEventView:
        if not connection.in_transaction():
            raise ValueError("审计追加需要调用方当前事务")
        draft = draft.model_copy(deep=True)
        scope = self._scope(connection, context)
        object_hash = hashlib.sha256(draft.object_ref.encode("utf-8")).digest()
        values = {
            **scope,
            "object": draft.object_ref,
            "object_hash": object_hash,
            "event": draft.event_id,
        }
        digest = parameter_digest(
            {"event": draft.model_dump(mode="json"), "actor_id": str(context.executor_id)}
        )
        connection.execute(
            text(
                "INSERT INTO governance.audit_sequence(environment_id,organization_id,object_hash,"
                "object_ref,sequence) VALUES(:environment,:organization,:object_hash,:object,0) "
                "ON CONFLICT DO NOTHING"
            ),
            values,
        )
        reference = connection.execute(
            text(
                "SELECT object_ref FROM governance.audit_sequence "
                "WHERE environment_id=:environment "
                "AND organization_id=:organization AND object_hash=:object_hash FOR UPDATE"
            ),
            values,
        ).scalar_one()
        if reference != draft.object_ref:
            raise AuditConflict("审计对象引用与登记摘要不一致")
        prior = (
            connection.execute(
                text(
                    "SELECT * FROM governance.audit_event WHERE environment_id=:environment "
                    "AND organization_id=:organization AND event_id=:event"
                ),
                values,
            )
            .mappings()
            .one_or_none()
        )
        if prior is not None:
            if prior["request_hash"] != digest:
                raise AuditConflict("原审计事件已经绑定其他内容或主体")
            return self._decode(prior)
        sequence = connection.execute(
            text(
                "UPDATE governance.audit_sequence SET sequence=sequence+1 "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND object_hash=:object_hash RETURNING sequence"
            ),
            values,
        ).scalar_one()
        event = AuditEventView.model_validate(
            {
                **draft.model_dump(),
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
                "version": "1",
                "created_by": context.executor_id,
                "created_at": datetime.now(UTC),
                "actor_id": context.executor_id,
                "sequence": str(sequence),
            }
        )
        self.schemas.validate_reference(AUDIT_SCHEMA, event.model_dump(mode="json"))
        document = event.model_dump()
        document.update(
            {
                "version": int(event.version),
                "sequence": int(event.sequence),
                "object_version": int(event.object_version),
                "outcome": event.outcome.value,
                "integrity_state": event.integrity_state.value,
                "evidence_refs": [item.root for item in event.evidence_refs],
                "object_hash": object_hash,
                "request_hash": digest,
            }
        )
        connection.execute(
            text(
                "INSERT INTO governance.audit_event(environment_id,organization_id,resource_id,"
                "version,created_by,created_at,event_id,event_type,run_id,step_id,trace_id,span_id,"
                "parent_span_id,actor_id,occurred_at,sequence,object_ref,object_version,outcome,"
                "evidence_refs,retention_policy_id,correction_of,correction_reason,integrity_state,"
                "object_hash,request_hash) VALUES(:environment_id,:organization_id,"
                ":resource_id,:version,"
                ":created_by,:created_at,:event_id,:event_type,:run_id,:step_id,:trace_id,:span_id,"
                ":parent_span_id,:actor_id,:occurred_at,:sequence,:object_ref,:object_version,"
                ":outcome,:evidence_refs,:retention_policy_id,:correction_of,:correction_reason,"
                ":integrity_state,:object_hash,:request_hash)"
            ).bindparams(bindparam("evidence_refs", type_=JSONB)),
            document,
        )
        return event
