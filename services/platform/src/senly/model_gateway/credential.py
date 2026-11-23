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
from senly.model_gateway.errors import (
    ModelCommandConflict,
    ModelInputError,
    ModelUnavailable,
)

RotationStatus = Literal["RotationPending", "Verified", "Failed", "Recovered"]


class CredentialRotationDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: UUID
    environment: Literal["PRODUCTION", "TEST"]
    credential_ref: UUID
    rotation_version: Annotated[str, Field(min_length=1, max_length=128)]
    service_owner: Annotated[str, Field(min_length=1, max_length=200)]
    verification_task: Annotated[str, Field(min_length=1, max_length=200)]
    recovery_condition: Annotated[str, Field(min_length=1, max_length=2000)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class CredentialRotationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rotation_id: UUID
    definition: CredentialRotationDefinition
    expected_model_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: RotationStatus
    created_by: UUID
    created_at: AwareDatetime
    verified_by: UUID | None
    verified_at: AwareDatetime | None
    verification_result: Literal["Passed", "Failed"] | None
    verification_ref: UUID | None
    recovered_by: UUID | None
    recovered_at: AwareDatetime | None
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class CredentialRotationService:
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
        rotation_id: UUID,
        document: dict[str, JsonValue],
    ) -> bool:
        if not 1 <= len(key) <= 128:
            raise ModelInputError("凭证轮换幂等键长度无效")
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "operation": operation,
            "key": key,
            "digest": parameter_digest(document),
            "object": rotation_id,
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
            raise ModelCommandConflict("凭证轮换幂等键已经绑定其他输入")
        return False

    def _rows(
        self, connection: Connection, context: TrustedExecutionContext, rotation_id: UUID | None
    ) -> list[RowMapping]:
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
        }
        clause = ""
        if rotation_id is not None:
            clause = " AND object_id=:rotation"
            parameters["rotation"] = rotation_id
        return list(
            connection.execute(
                text(
                    "SELECT object_id,operation,principal_id,created_at,request_document "
                    "FROM model_gateway.command WHERE environment_id=:environment "
                    "AND organization_id=:organization AND operation IN "
                    "('model_credential.rotate','model_credential.verify',"
                    "'model_credential.recover')" + clause + " ORDER BY created_at,object_id"
                ),
                parameters,
            ).mappings()
        )

    def _decode(self, rows: list[RowMapping]) -> list[CredentialRotationRecord]:
        grouped: dict[UUID, list[RowMapping]] = {}
        order: list[UUID] = []
        for row in rows:
            if row["object_id"] not in grouped:
                grouped[row["object_id"]] = []
                order.append(row["object_id"])
            grouped[row["object_id"]].append(row)
        records: list[CredentialRotationRecord] = []
        for rotation_id in order:
            events = grouped[rotation_id]
            rotate = next(
                (row for row in events if row["operation"] == "model_credential.rotate"), None
            )
            if rotate is None or rotate["request_document"] is None:
                raise ModelUnavailable("凭证轮换缺少原轮换记录")
            record = CredentialRotationRecord.model_validate(
                cast(dict[str, Any], rotate["request_document"])
            )
            for event in events:
                if event["operation"] == "model_credential.rotate":
                    continue
                document = cast(dict[str, Any], event["request_document"] or {})
                if event["operation"] == "model_credential.verify":
                    result = cast(str | None, document.get("result"))
                    if result not in {"Passed", "Failed"}:
                        raise ModelUnavailable("凭证轮换验证结果无效")
                    record = record.model_copy(
                        update={
                            "status": "Verified" if result == "Passed" else "Failed",
                            "verified_by": event["principal_id"],
                            "verified_at": event["created_at"],
                            "verification_result": result,
                            "verification_ref": UUID(cast(str, document["verification_ref"])),
                            "version": str(int(record.version) + 1),
                        }
                    )
                else:
                    record = record.model_copy(
                        update={
                            "status": "Recovered",
                            "recovered_by": event["principal_id"],
                            "recovered_at": event["created_at"],
                            "version": str(int(record.version) + 1),
                        }
                    )
            records.append(record)
        return records

    def list_rotations(
        self, context: TrustedExecutionContext, model_id: UUID
    ) -> list[CredentialRotationRecord]:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            records = self._decode(self._rows(connection, context, None))
        return [record for record in records if record.definition.model_id == model_id]

    def get(self, context: TrustedExecutionContext, rotation_id: UUID) -> CredentialRotationRecord:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            records = self._decode(self._rows(connection, context, rotation_id))
        if not records:
            raise ModelUnavailable("当前范围没有对应凭证轮换记录")
        return records[0]

    def latest(
        self, context: TrustedExecutionContext, model_id: UUID
    ) -> CredentialRotationRecord | None:
        records = self.list_rotations(context, model_id)
        return records[-1] if records else None

    def rotate(
        self,
        context: TrustedExecutionContext,
        definition: CredentialRotationDefinition,
        *,
        expected_model_version: str,
        current_credential_ref: UUID,
        key: str,
    ) -> CredentialRotationRecord:
        if definition.credential_ref != current_credential_ref:
            raise ModelInputError("凭证引用与当前模型配置不一致")
        rotation_id = uuid4()
        now = datetime.now(UTC)
        record = CredentialRotationRecord(
            rotation_id=rotation_id,
            definition=definition,
            expected_model_version=expected_model_version,
            status="RotationPending",
            created_by=context.executor_id,
            created_at=now,
            verified_by=None,
            verified_at=None,
            verification_result=None,
            verification_ref=None,
            recovered_by=None,
            recovered_at=None,
            version="1",
        )
        with self.engine.begin() as connection:
            self._scope(connection, context)
            fresh = self._append(
                connection,
                context,
                operation="model_credential.rotate",
                key=key,
                rotation_id=rotation_id,
                document=record.model_dump(mode="json"),
            )
            if fresh:
                self._audit(
                    connection,
                    context,
                    rotation_id,
                    definition,
                    "model_credential_rotation_started",
                    Outcome.Accepted,
                    now,
                    1,
                )
            stored = self._decode(self._rows(connection, context, rotation_id))
        if not stored:
            raise ModelUnavailable("凭证轮换记录未保存")
        return stored[0]

    def verify(
        self,
        context: TrustedExecutionContext,
        rotation_id: UUID,
        *,
        result: Literal["Passed", "Failed"],
        verification_ref: UUID,
        expected_version: str,
        key: str,
    ) -> CredentialRotationRecord:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            current = self._decode(self._rows(connection, context, rotation_id))
            if not current:
                raise ModelUnavailable("当前范围没有对应凭证轮换记录")
            record = current[0]
            if record.status != "RotationPending":
                raise ModelInputError("凭证轮换不处于待验证状态")
            if record.version != expected_version:
                raise ModelCommandConflict("凭证轮换版本已经变化")
            fresh = self._append(
                connection,
                context,
                operation="model_credential.verify",
                key=key,
                rotation_id=rotation_id,
                document={
                    "result": result,
                    "verification_ref": str(verification_ref),
                    "expected_version": expected_version,
                },
            )
            if fresh:
                self._audit(
                    connection,
                    context,
                    rotation_id,
                    record.definition,
                    "model_credential_rotation_verified",
                    Outcome.Succeeded if result == "Passed" else Outcome.Failed,
                    datetime.now(UTC),
                    int(record.version) + 1,
                )
            stored = self._decode(self._rows(connection, context, rotation_id))
        return stored[0]

    def recover(
        self,
        context: TrustedExecutionContext,
        rotation_id: UUID,
        *,
        expected_version: str,
        key: str,
    ) -> CredentialRotationRecord:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            current = self._decode(self._rows(connection, context, rotation_id))
            if not current:
                raise ModelUnavailable("当前范围没有对应凭证轮换记录")
            record = current[0]
            if record.status != "Verified" or record.verification_result != "Passed":
                raise ModelInputError("凭证轮换尚未通过验证，不能恢复启用")
            if record.version != expected_version:
                raise ModelCommandConflict("凭证轮换版本已经变化")
            fresh = self._append(
                connection,
                context,
                operation="model_credential.recover",
                key=key,
                rotation_id=rotation_id,
                document={"expected_version": expected_version},
            )
            if fresh:
                self._audit(
                    connection,
                    context,
                    rotation_id,
                    record.definition,
                    "model_credential_recovered",
                    Outcome.Succeeded,
                    datetime.now(UTC),
                    int(record.version) + 1,
                )
            stored = self._decode(self._rows(connection, context, rotation_id))
        return stored[0]

    def require_ready(
        self, connection: Connection, context: TrustedExecutionContext, model_id: UUID
    ) -> None:
        self._scope(connection, context)
        records = self._decode(self._rows(connection, context, None))
        latest = None
        for record in records:
            if record.definition.model_id == model_id:
                latest = record
        if latest is not None and latest.status in {"RotationPending", "Failed"}:
            raise PermissionError("当前模型凭证轮换尚未完成或验证失败，拒绝新增调用")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        rotation_id: UUID,
        definition: CredentialRotationDefinition,
        event_type: str,
        outcome: Outcome,
        occurred_at: datetime,
        object_version: int,
    ) -> None:
        if self.audit is None:
            return
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=uuid4(),
                resource_id=rotation_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=occurred_at,
                object_ref=f"model-credential:{definition.model_id}:{rotation_id}",
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[
                    EvidenceRef(f"model:{definition.model_id}"),
                    EvidenceRef(f"credential:{definition.credential_ref}"),
                ],
                retention_policy_id=definition.credential_ref,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
