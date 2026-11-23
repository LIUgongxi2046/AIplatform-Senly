from datetime import UTC, datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import ModelCommandConflict, ModelInputError, ModelUnavailable

AccessStatus = Literal["Pending", "Authorized", "Rejected", "Revoked", "Expired"]


class ModelAccessDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: UUID
    model_revision: Annotated[int, Field(gt=0)]
    consumer_kind: Literal["APPLICATION", "PROJECT", "SERVICE"]
    consumer_id: UUID
    application_id: UUID
    environment: Literal["DEVELOPMENT", "TEST", "PRODUCTION"]
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    actions: Annotated[list[str], Field(min_length=1)]
    scope_ref: UUID
    budget_scope_id: UUID
    quota_policy_ref: UUID
    valid_from: AwareDatetime
    expires_at: AwareDatetime
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class ModelAccessRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_id: UUID
    definition: ModelAccessDefinition
    status: AccessStatus
    requested_by: UUID
    requested_at: AwareDatetime
    decided_by: UUID | None
    decided_at: AwareDatetime | None
    decision_reason: str | None
    revoked_by: UUID | None
    revoked_at: AwareDatetime | None
    revocation_reason: str | None
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]

    @property
    def effective(self) -> bool:
        now = datetime.now(UTC)
        return (
            self.status == "Authorized"
            and self.definition.valid_from <= now < self.definition.expires_at
        )


TYPE_OPERATIONS = ("model_access.request", "model_access.decision", "model_access.revoke")


class ModelAccessService:
    def __init__(self, engine: Engine, audit: AuditStore | None = None) -> None:
        self.engine = engine
        self.audit = audit

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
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

    def _append(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        access_id: UUID,
        document: dict[str, JsonValue],
    ) -> bool:
        if not 1 <= len(key) <= 128:
            raise ModelInputError("模型调用授权幂等键长度无效")
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "operation": operation,
            "key": key,
            "digest": parameter_digest(document),
            "object": access_id,
            "document": document,
        }
        created = connection.execute(
            text(
                "INSERT INTO model_gateway.command(environment_id,organization_id,principal_id,"
                "operation,client_key,request_hash,object_id,request_document) VALUES "
                "(:environment,:organization,:principal,:operation,:key,:digest,:object,:document) "
                "ON CONFLICT DO NOTHING RETURNING object_id"
            ).bindparams(bindparam("document", type_=JSONB)),
            values,
        ).scalar_one_or_none()
        if created is not None:
            return True
        prior = connection.execute(
            text(
                "SELECT request_hash FROM model_gateway.command WHERE environment_id=:environment "
                "AND organization_id=:organization AND principal_id=:principal "
                "AND operation=:operation AND client_key=:key"
            ),
            values,
        ).scalar_one()
        if prior != values["digest"]:
            raise ModelCommandConflict("模型调用授权幂等键已经绑定其他输入")
        return False

    def _event_rows(
        self, connection: Connection, context: TrustedExecutionContext, access_id: UUID | None
    ) -> list[RowMapping]:
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
        }
        clause = ""
        if access_id is not None:
            clause = " AND object_id=:access"
            parameters["access"] = access_id
        rows = connection.execute(
            text(
                "SELECT object_id,operation,principal_id,created_at,request_document "
                "FROM model_gateway.command WHERE environment_id=:environment "
                "AND organization_id=:organization AND operation IN "
                "('model_access.request','model_access.decision','model_access.revoke')"
                + clause
                + " ORDER BY created_at,object_id"
            ),
            parameters,
        ).mappings()
        return list(rows)

    def _decode(self, rows: list[RowMapping]) -> list[ModelAccessRecord]:
        grouped: dict[UUID, list[RowMapping]] = {}
        order: list[UUID] = []
        for row in rows:
            key = row["object_id"]
            if key not in grouped:
                grouped[key] = []
                order.append(key)
            grouped[key].append(row)
        records: list[ModelAccessRecord] = []
        for key in order:
            events = grouped[key]
            request = next(
                (row for row in events if row["operation"] == "model_access.request"), None
            )
            if request is None or request["request_document"] is None:
                raise ModelUnavailable("模型调用授权缺少原申请记录")
            record = ModelAccessRecord.model_validate(
                cast(dict[str, Any], request["request_document"])
            )
            for event in events:
                if event["operation"] == "model_access.request":
                    continue
                document = cast(dict[str, Any], event["request_document"] or {})
                if event["operation"] == "model_access.decision":
                    status = cast(str | None, document.get("status"))
                    if status not in {"Authorized", "Rejected"}:
                        raise ModelUnavailable("模型调用授权决定状态无效")
                    record = record.model_copy(
                        update={
                            "status": status,
                            "decided_by": event["principal_id"],
                            "decided_at": event["created_at"],
                            "decision_reason": cast(str | None, document.get("reason")),
                            "version": str(int(record.version) + 1),
                        }
                    )
                else:
                    record = record.model_copy(
                        update={
                            "status": "Revoked",
                            "revoked_by": event["principal_id"],
                            "revoked_at": event["created_at"],
                            "revocation_reason": cast(str | None, document.get("reason")),
                            "version": str(int(record.version) + 1),
                        }
                    )
            if record.status == "Authorized" and datetime.now(UTC) >= record.definition.expires_at:
                record = record.model_copy(update={"status": "Expired"})
            records.append(record)
        return records

    def list_records(
        self,
        context: TrustedExecutionContext,
        *,
        model_id: UUID | None = None,
        application_id: UUID | None = None,
        status: AccessStatus | None = None,
    ) -> list[ModelAccessRecord]:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            records = self._decode(self._event_rows(connection, context, None))
        result = [
            record
            for record in records
            if (model_id is None or record.definition.model_id == model_id)
            and (application_id is None or record.definition.application_id == application_id)
            and (status is None or record.status == status)
        ]
        return result

    def get(self, context: TrustedExecutionContext, access_id: UUID) -> ModelAccessRecord:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            records = self._decode(self._event_rows(connection, context, access_id))
        if not records:
            raise ModelUnavailable("当前范围没有对应模型调用授权")
        return records[0]

    def request(
        self,
        context: TrustedExecutionContext,
        definition: ModelAccessDefinition,
        key: str,
    ) -> ModelAccessRecord:
        if definition.valid_from >= definition.expires_at:
            raise ModelInputError("模型调用授权期限无效")
        if not definition.actions:
            raise ModelInputError("模型调用授权需要动作")
        access_id = uuid4()
        now = datetime.now(UTC)
        record = ModelAccessRecord(
            access_id=access_id,
            definition=definition,
            status="Pending",
            requested_by=context.executor_id,
            requested_at=now,
            decided_by=None,
            decided_at=None,
            decision_reason=None,
            revoked_by=None,
            revoked_at=None,
            revocation_reason=None,
            version="1",
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            fresh = self._append(
                connection,
                context,
                operation="model_access.request",
                key=key,
                access_id=access_id,
                document=record.model_dump(mode="json"),
            )
            if fresh and self.audit is not None:
                self._audit(
                    connection,
                    context,
                    access_id,
                    definition,
                    "model_access_requested",
                    "Accepted",
                    [f"model:{definition.model_id}", f"model-access:{access_id}"],
                    now,
                )
            stored = self._decode(self._event_rows(connection, context, access_id))
        if not stored:
            raise ModelUnavailable("模型调用授权申请未保存")
        return stored[0]

    def decide(
        self,
        context: TrustedExecutionContext,
        access_id: UUID,
        *,
        decision: Literal["APPROVE", "REJECT"],
        expected_version: str,
        reason: str,
        key: str,
    ) -> ModelAccessRecord:
        if not reason.strip():
            raise ModelInputError("模型调用授权决定需要依据")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            current = self._decode(self._event_rows(connection, context, access_id))
            if not current:
                raise ModelUnavailable("当前范围没有对应模型调用授权")
            record = current[0]
            if record.status != "Pending":
                raise ModelInputError("模型调用授权不处于待审批状态")
            if record.version != expected_version:
                raise ModelCommandConflict("模型调用授权版本已经变化")
            if context.executor_id == record.requested_by:
                raise PermissionError("申请人不能审批本人的模型调用授权")
            if decision == "APPROVE" and datetime.now(UTC) >= record.definition.expires_at:
                raise ModelInputError("模型调用授权期限已经结束")
            document: dict[str, JsonValue] = {
                "decision": decision,
                "status": "Authorized" if decision == "APPROVE" else "Rejected",
                "reason": reason,
                "expected_version": expected_version,
            }
            fresh = self._append(
                connection,
                context,
                operation="model_access.decision",
                key=key,
                access_id=access_id,
                document=document,
            )
            if fresh and self.audit is not None:
                self._audit(
                    connection,
                    context,
                    access_id,
                    record.definition,
                    "model_access_decided",
                    "Succeeded" if decision == "APPROVE" else "Rejected",
                    [f"model:{record.definition.model_id}", f"model-access:{access_id}"],
                    datetime.now(UTC),
                )
            stored = self._decode(self._event_rows(connection, context, access_id))
        return stored[0]

    def revoke(
        self,
        context: TrustedExecutionContext,
        access_id: UUID,
        *,
        expected_version: str,
        reason: str,
        key: str,
    ) -> ModelAccessRecord:
        if not reason.strip():
            raise ModelInputError("模型调用授权收回需要依据")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            current = self._decode(self._event_rows(connection, context, access_id))
            if not current:
                raise ModelUnavailable("当前范围没有对应模型调用授权")
            record = current[0]
            if record.status not in {"Pending", "Authorized"}:
                raise ModelInputError("当前模型调用授权不能收回")
            if record.version != expected_version:
                raise ModelCommandConflict("模型调用授权版本已经变化")
            fresh = self._append(
                connection,
                context,
                operation="model_access.revoke",
                key=key,
                access_id=access_id,
                document={"reason": reason, "expected_version": expected_version},
            )
            if fresh and self.audit is not None:
                self._audit(
                    connection,
                    context,
                    access_id,
                    record.definition,
                    "model_access_revoked",
                    "Succeeded",
                    [f"model:{record.definition.model_id}", f"model-access:{access_id}"],
                    datetime.now(UTC),
                )
            stored = self._decode(self._event_rows(connection, context, access_id))
        return stored[0]

    def require(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        model_id: UUID,
        model_revision: int,
        application_id: UUID,
        budget_scope_id: UUID,
        purpose: str,
        action: str = "model.call",
    ) -> ModelAccessRecord:
        self._scope(connection, context)
        records = self._decode(self._event_rows(connection, context, None))
        now = datetime.now(UTC)
        for record in records:
            definition = record.definition
            if (
                definition.model_id == model_id
                and definition.model_revision == model_revision
                and definition.application_id == application_id
                and definition.budget_scope_id == budget_scope_id
                and definition.purpose == purpose
                and action in definition.actions
                and record.status == "Authorized"
                and definition.valid_from <= now < definition.expires_at
            ):
                return record
        raise PermissionError("当前应用没有有效的模型调用授权")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        access_id: UUID,
        definition: ModelAccessDefinition,
        event_type: str,
        outcome: Literal["Accepted", "Succeeded", "Rejected"],
        evidence: list[str],
        occurred_at: datetime,
        revision: int = 1,
    ) -> None:
        if self.audit is None:
            return
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=uuid4(),
                resource_id=access_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=occurred_at,
                object_ref=f"model-access:{access_id}",
                object_version=str(revision),
                outcome=Outcome(outcome),
                evidence_refs=[EvidenceRef(item) for item in evidence],
                retention_policy_id=definition.scope_ref,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
