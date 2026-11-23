from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.contracts.personal_models import NotificationDeliveryInput, NotificationDeliveryResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope

INPUT_REF = "urn:senly:lld:personal:1.0.0#/$defs/NotificationDeliveryInput"
RESULT_REF = "urn:senly:lld:personal:1.0.0#/$defs/NotificationDeliveryResult"
QUEUE = "SIMULATED-workbench-delivery"
NODE = "workbench-delivery"
COMPLETION_RULE = "SIMULATED-workbench-delivery-v1"


class WorkbenchDeliveryManifest(SimulatedManifestProvider):
    def __init__(self, admission: Admission, results: ResultStore) -> None:
        super().__init__({admission.manifest_id: admission})
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction() or context.action != "notification.deliver":
            raise PermissionError("工作台发送需要当前服务授权与事务")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前通知发送发布不可用")
        NotificationDeliveryInput.model_validate(request.input.variables)
        if (request.input.resource_ids or request.context_grant_id is not None
            or request.input.source_event_id is not None):
            raise PermissionError("通知发送请求包含未经登记的资源")
        if context.purpose != request.purpose:
            raise PermissionError("通知发送用途与当前授权不一致")
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != COMPLETION_RULE:
            return False
        row = connection.execute(text(
            "SELECT a.*,s.status AS step_status,s.result_ref,m.sent_at "
            "FROM personal.notification_delivery_attempt a "
            "JOIN runtime.step s ON s.environment_id=a.environment_id "
            "AND s.organization_id=a.organization_id AND s.run_id=a.delivery_run_id "
            "AND s.step_id=a.delivery_step_id JOIN personal.notification_message m "
            "ON m.environment_id=a.environment_id AND m.organization_id=a.organization_id "
            "AND m.notification_id=a.notification_id WHERE a.environment_id=:environment_id "
            "AND a.organization_id=:organization_id AND a.delivery_run_id=:run_id "
            "AND a.status IN ('Sent','Delivered')"
        ), scope.parameters()).mappings().one_or_none()
        if row is None or row["step_status"] != "Succeeded" or row["result_ref"] is None:
            return False
        stored = self.results.read(connection, scope, UUID(str(row["result_ref"])))
        if str(stored.schema_id) != RESULT_REF or stored.schema_version != "1.0.0":
            return False
        result = NotificationDeliveryResult.model_validate(stored.content)
        return (
            result.environment_id == row["environment_id"]
            and result.organization_id == row["organization_id"]
            and result.run_id == row["delivery_run_id"]
            and result.step_id == row["delivery_step_id"]
            and result.job_id == row["delivery_job_id"]
            and result.notification_id == row["notification_id"]
            and result.receiver_id == row["receiver_id"]
            and result.attempt_id == row["attempt_id"]
            and result.status.value == "Sent"
            and result.sent_at is not None and result.sent_at == row["sent_at"]
            and result.error is None
        )


def simulated_workbench_manifest(
    application_id: UUID, manifest_id: UUID, results: ResultStore
) -> WorkbenchDeliveryManifest:
    admission = Admission(
        application_id=application_id, manifest_id=manifest_id,
        input_schema_ref=INPUT_REF, completion_rule_ref=COMPLETION_RULE,
        nodes=(NodeDefinition(NODE, queue=QUEUE),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
            evidence_refs=[], not_applicable_reason="SIMULATED工作台通知发送没有源交易",
        ),
    )
    return WorkbenchDeliveryManifest(admission, results)
