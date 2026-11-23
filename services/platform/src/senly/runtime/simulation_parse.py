from collections.abc import Callable
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider

PARSE_QUEUE = "SIMULATED-document-parse"
PARSE_NODE_KEY = "document-parse"
PARSE_INPUT_SCHEMA_REF = "urn:senly:simulation:document-parse-input:1.0.0"
PARSE_INPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": PARSE_INPUT_SCHEMA_REF,
    "type": "object",
    "required": ["document_id", "document_version"],
    "properties": {
        "document_id": {"type": "string", "format": "uuid"},
        "document_version": {"type": "string", "pattern": "^[1-9][0-9]*$"},
    },
    "additionalProperties": False,
}


type DocumentAuthority = Callable[[Connection, TrustedExecutionContext, UUID, int], None]


class SimulatedParseManifestProvider(SimulatedManifestProvider):
    def __init__(self, admission: Admission, document_authority: DocumentAuthority) -> None:
        super().__init__({admission.manifest_id: admission})
        self.document_authority = document_authority

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission:
        raise PermissionError("模拟文档解析需要同事务核验当前文档")

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction():
            raise ValueError("模拟文档解析需要调用方当前事务")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前模拟解析发布不可用")
        if context.resource_id != admission.application_id or context.action != "application.run":
            raise PermissionError("当前主体没有应用执行授权")
        variables = request.input.variables
        if set(variables) != {"document_id", "document_version"}:
            raise ValueError("解析输入需要原文档及版本")
        document_text = variables["document_id"]
        if not isinstance(document_text, str):
            raise ValueError("文档编号无效")
        document_id = UUID(document_text)
        version_text = variables["document_version"]
        if (
            not isinstance(version_text, str)
            or not version_text.isascii()
            or (not version_text.isdecimal() or version_text.startswith("0"))
        ):
            raise ValueError("文档版本无效")
        version = int(version_text)
        if version > 9223372036854775807:
            raise ValueError("文档版本超出数据库范围")
        if request.input.resource_ids != [document_id] or request.context_grant_id is not None:
            raise PermissionError("解析任务必须引用当前原文档")
        if request.input.source_event_id is not None:
            raise PermissionError("当前模拟解析入口不能声明触发器事件")
        if context.purpose != request.purpose:
            raise PermissionError("当前授权用途与任务用途不一致")
        self.document_authority(connection, context, document_id, version)
        admission.document()
        return admission


def simulated_parse_manifest(
    application_id: UUID, manifest_id: UUID, document_authority: DocumentAuthority
) -> SimulatedParseManifestProvider:
    admission = Admission(
        application_id=application_id,
        manifest_id=manifest_id,
        input_schema_ref=PARSE_INPUT_SCHEMA_REF,
        completion_rule_ref="SIMULATED-document-parse-completion-v1",
        nodes=(NodeDefinition(PARSE_NODE_KEY, queue=PARSE_QUEUE),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED文档解析没有源交易",
        ),
    )
    return SimulatedParseManifestProvider(admission, document_authority)
