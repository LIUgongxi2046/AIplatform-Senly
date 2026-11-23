from typing import Any, cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import CapabilityVerificationResult
from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.verification_worker import VERIFICATION_RESULT_SCHEMA
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope

VERIFICATION_INPUT_SCHEMA = "urn:senly:simulation:model-verification-input:1.0.0"
VERIFICATION_COMPLETION = "SIMULATED-model-verification-completion-v1"
VERIFICATION_INPUT_DEFINITION: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": VERIFICATION_INPUT_SCHEMA,
    "type": "object",
    "required": ["verification_id", "model_id", "verification_input"],
    "properties": {
        "verification_id": {"type": "string", "format": "uuid"},
        "model_id": {"type": "string", "format": "uuid"},
        "verification_input": {
            "$ref": "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationInput"
        },
    },
    "additionalProperties": False,
}


class SimulatedVerificationManifestProvider(SimulatedManifestProvider):
    def __init__(self, admissions: dict[UUID, Admission], results: ResultStore) -> None:
        super().__init__(admissions)
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction():
            raise ValueError("模拟模型验证需要调用方当前事务")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前模拟模型验证发布不可用")
        if context.action != "model.verify" or context.purpose != request.purpose:
            raise PermissionError("模型验证发布与当前授权不一致")
        if request.input.resource_ids or request.context_grant_id is not None:
            raise PermissionError("模型验证不接受额外内容资源")
        if request.input.source_event_id is not None:
            raise PermissionError("模型验证不能声明触发器事件")
        variables = request.input.variables
        if variables.get("model_id") != str(context.resource_id):
            raise PermissionError("模型验证发布与授权模型不一致")
        admission.document()
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != VERIFICATION_COMPLETION:
            return False
        row = connection.execute(
            text(
                "SELECT v.document,s.result_ref,s.status FROM model_gateway.verification v "
                "JOIN model_gateway.verification_authority a USING "
                "(environment_id,organization_id,verification_id,run_id) "
                "JOIN runtime.step s ON s.environment_id=a.environment_id "
                "AND s.organization_id=a.organization_id AND s.run_id=a.run_id "
                "AND s.step_id=a.step_id WHERE v.environment_id=:environment_id "
                "AND v.organization_id=:organization_id AND v.run_id=:run_id"
            ),
            scope.parameters(),
        ).one_or_none()
        if row is None or row.status != "Succeeded" or row.result_ref is None:
            return False
        result = self.results.read(connection, scope, row.result_ref)
        document = CapabilityVerificationResult.model_validate(row.document)
        return (
            document.status.value == "Passed"
            and str(result.schema_id) == VERIFICATION_RESULT_SCHEMA
            and result.schema_version == "1.0.0"
            and document.result_ref == str(row.result_ref)
            and cast(dict[str, Any], result.content) == document.model_dump(mode="json")
        )


def simulated_verification_manifest(
    application_id: UUID, manifest_id: UUID, results: ResultStore, queue: str, node_key: str
) -> SimulatedVerificationManifestProvider:
    admission = Admission(
        application_id=application_id,
        manifest_id=manifest_id,
        input_schema_ref=VERIFICATION_INPUT_SCHEMA,
        completion_rule_ref=VERIFICATION_COMPLETION,
        nodes=(NodeDefinition(node_key, queue=queue),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED模型验证没有源交易",
        ),
    )
    return SimulatedVerificationManifestProvider({manifest_id: admission}, results)
