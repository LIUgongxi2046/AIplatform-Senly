from typing import cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.contracts.personal_models import (
    NotificationConsumptionInput,
    NotificationConsumptionResult,
)
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope

INPUT_REF = "urn:senly:lld:personal:1.0.0#/$defs/NotificationConsumptionInput"
RESULT_REF = "urn:senly:lld:personal:1.0.0#/$defs/NotificationConsumptionResult"
QUEUE = "SIMULATED-notification-consume"
NODE = "notification-consumption"
COMPLETION_RULE = "SIMULATED-notification-consumption-v1"


class NotificationManifest(SimulatedManifestProvider):
    def __init__(self, admission: Admission, results: ResultStore) -> None:
        super().__init__({admission.manifest_id: admission})
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction() or context.action != "notification.consume":
            raise PermissionError("通知消费需要事务与当前消费授权")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前通知消费发布不可用")
        NotificationConsumptionInput.model_validate(request.input.variables)
        if (
            request.input.resource_ids or request.context_grant_id is not None
            or request.input.source_event_id is not None
            or context.purpose != request.purpose
        ):
            raise PermissionError("通知消费请求与原事件或用途不一致")
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != COMPLETION_RULE:
            return False
        row = connection.execute(text(
            "SELECT c.*,s.status AS step_status,s.result_ref "
            "FROM personal.notification_consumption c "
            "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
            "WHERE c.environment_id=:environment_id AND c.organization_id=:organization_id "
            "AND c.run_id=:run_id AND c.state='SUCCEEDED'"
        ), scope.parameters()).mappings().one_or_none()
        if row is None or row["step_status"] != "Succeeded" or row["result_ref"] is None:
            return False
        stored = self.results.read(connection, scope, UUID(str(row["result_ref"])))
        if str(stored.schema_id) != RESULT_REF or stored.schema_version != "1.0.0":
            return False
        result = NotificationConsumptionResult.model_validate(stored.content)
        expected = (
            row["environment_id"], row["organization_id"], row["source_kind"], row["event_id"],
            row["source_resource_id"], str(row["source_version"]), row["receiver_id"],
            row["run_id"],
            row["step_id"], row["job_id"],
        )
        actual = (
            result.environment_id, result.organization_id, result.source_kind.value,
            result.event_id,
            result.source_resource_id, result.source_version, result.receiver_id, result.run_id,
            result.step_id, result.job_id,
        )
        if actual != expected or result.state.value != "SUCCEEDED" or result.error is not None:
            return False
        ids = connection.execute(text(
            "SELECT notification_id FROM personal.notification_message WHERE "
            "environment_id=:environment_id AND organization_id=:organization_id "
            "AND source_kind=:kind AND event_id=:event AND source_resource_id=:resource "
            "AND source_version=:version AND receiver_id=:receiver"
        ), {
            **scope.parameters(), "kind": row["source_kind"], "event": row["event_id"],
            "resource": row["source_resource_id"], "version": row["source_version"],
            "receiver": row["receiver_id"],
        }).scalars().all()
        return bool(ids) and set(cast(list[UUID], ids)) == set(result.notification_ids)


def simulated_notification_manifest(
    application_id: UUID, manifest_id: UUID, results: ResultStore
) -> NotificationManifest:
    admission = Admission(
        application_id=application_id, manifest_id=manifest_id,
        input_schema_ref=INPUT_REF, completion_rule_ref=COMPLETION_RULE,
        nodes=(NodeDefinition(NODE, queue=QUEUE),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
            evidence_refs=[], not_applicable_reason="SIMULATED通知消费没有源交易",
        ),
    )
    return NotificationManifest(admission, results)
