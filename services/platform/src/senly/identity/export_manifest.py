from typing import Any, cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.export_worker import export_checksum
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope

EXPORT_QUEUE = "SIMULATED-identity-export"
EXPORT_NODE_KEY = "identity-export"
EXPORT_INPUT_SCHEMA_REF = "urn:senly:simulation:identity-export-input:1.0.0"
EXPORT_RESULT_SCHEMA_REF = "urn:senly:lld:identity:1.0.0#/$defs/IdentityDirectoryExportResult"
EXPORT_COMPLETION_RULE = "SIMULATED-identity-export-completion-v1"
EXPORT_INPUT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": EXPORT_INPUT_SCHEMA_REF,
    "type": "object",
    "required": ["export_id"],
    "properties": {"export_id": {"type": "string", "format": "uuid"}},
    "additionalProperties": False,
}


class SimulatedIdentityExportManifest(SimulatedManifestProvider):
    def __init__(self, admissions: dict[UUID, Admission], results: ResultStore) -> None:
        super().__init__(admissions)
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction():
            raise ValueError("身份导出需要调用方当前事务")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前身份导出发布不可用")
        if context.action not in {
            "organization.export",
            "identity_mapping.export",
            "workspace.export",
            "credential_reference.export",
        }:
            raise PermissionError("当前主体没有身份目录导出授权")
        if request.input.resource_ids or request.context_grant_id is not None:
            raise PermissionError("身份目录导出不接受内容资源")
        if request.input.source_event_id is not None or context.purpose != request.purpose:
            raise PermissionError("身份目录导出用途或触发来源无效")
        admission.document()
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != EXPORT_COMPLETION_RULE:
            return False
        row = (
            connection.execute(
                text(
                    "SELECT e.export_id,e.step_id,e.result_ref,e.checksum,s.status "
                    "FROM identity.directory_export e JOIN runtime.step s "
                    "USING(environment_id,organization_id,run_id,step_id) "
                    "WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id "
                    "AND e.run_id=:run_id AND e.state='Ready'"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["status"] != "Succeeded":
            return False
        result = self.results.read(connection, scope, UUID(row["result_ref"]))
        if str(result.schema_id) != EXPORT_RESULT_SCHEMA_REF or result.schema_version != "1.0.0":
            return False
        content = cast(dict[str, Any], result.content)
        return (
            export_checksum(content) == row["checksum"]
            and content["export_id"] == str(row["export_id"])
            and content["run_id"] == str(scope.run_id)
            and content["step_id"] == str(row["step_id"])
        )


def simulated_identity_export_manifest(
    application_id: UUID, manifest_id: UUID, results: ResultStore
) -> SimulatedIdentityExportManifest:
    admission = Admission(
        application_id=application_id,
        manifest_id=manifest_id,
        input_schema_ref=EXPORT_INPUT_SCHEMA_REF,
        completion_rule_ref=EXPORT_COMPLETION_RULE,
        nodes=(NodeDefinition(EXPORT_NODE_KEY, queue=EXPORT_QUEUE),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED身份目录导出没有源交易",
        ),
    )
    return SimulatedIdentityExportManifest({manifest_id: admission}, results)
