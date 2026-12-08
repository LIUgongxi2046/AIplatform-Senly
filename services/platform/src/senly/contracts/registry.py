from collections.abc import Iterable, Mapping
from copy import copy, deepcopy
from typing import Any, cast
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from pydantic import BaseModel, JsonValue
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from senly.contracts.bindings import DefinitionSchemaBinding
from senly.contracts.core_models import (
    ControlledResult,
    WaitDecision1,
    WaitDecision2,
    WaitDecisionInput,
)
from senly.contracts.models import (
    CreateRunRequest,
    EventData3,
    EventType,
    MessageContent,
    MessageResult,
    ResourceType,
    StreamEvent,
)
from senly.contracts.runtime_models import StepResult
from senly.contracts.tool_models import QuestionType

type Schema = Mapping[str, Any] | bool


class SchemaRegistry:
    def __init__(
        self,
        schema: Mapping[str, Any],
        dependencies: Iterable[Mapping[str, Any]] = (),
        *,
        base_uri: str | None = None,
        named_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        self._schema = deepcopy(schema)
        candidate_uri: object = base_uri if base_uri is not None else self._schema.get("$id")
        if not isinstance(candidate_uri, str) or not candidate_uri.strip():
            raise ValueError("需要明确的Schema资源URI")
        self._uri = candidate_uri
        self.definition_names = frozenset(self._schema.get("$defs", {}))
        documents: list[tuple[str, Mapping[str, Any]]] = [(self._uri, self._schema)]
        documents.extend((document["$id"], document) for document in deepcopy(list(dependencies)))
        if named_dependencies is not None:
            documents.extend(deepcopy(list(named_dependencies.items())))
        resources: dict[str, Resource[Schema]] = {}
        for source_uri, document in documents:
            Draft202012Validator.check_schema(document)
            if document.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
                raise ValueError("Schema必须使用Draft 2020-12")
            aliases = {source_uri}
            if "$id" in document:
                aliases.add(document["$id"])
            overlap = aliases & resources.keys()
            if overlap:
                raise ValueError("Schema标识重复 " + ", ".join(sorted(overlap)))
            resource = Resource.from_contents(document, default_specification=DRAFT202012)
            for alias in sorted(aliases):
                resources[alias] = resource
        self._resources = Registry[Schema]().with_resources(resources.items())
        for schema_id, resource in resources.items():
            pending = [(resource, self._resources.resolver(schema_id))]
            while pending:
                current, context = pending.pop()
                if isinstance(current.contents, Mapping) and "$ref" in current.contents:
                    context.lookup(current.contents["$ref"])
                for child in current.subresources():
                    pending.append((child, context.in_subresource(child)))

    def require_definitions(self, names: Iterable[str]) -> None:
        missing = set(names) - self.definition_names
        if missing:
            raise ValueError("发布缺少Schema定义 " + ", ".join(sorted(missing)))

    def require_stream_events(self, names: Iterable[str]) -> None:
        self.require_definitions(["StreamEvent"])
        required = set(names)
        registered = self._schema["$defs"]["StreamEvent"]["properties"]["event_type"]["enum"]
        missing = required - set(registered)
        if missing:
            raise ValueError("发布包含未登记事件 " + ", ".join(sorted(missing)))
        if required & {"message.updated", "message.completed"}:
            self.require_definitions(["MessageResult", "MessageContent"])

    def for_resource(self, uri: str) -> "SchemaRegistry":
        document = self._resources.resolver().lookup(uri).contents
        if not isinstance(document, Mapping):
            raise ValueError("Schema资源必须为对象")
        scoped = copy(self)
        scoped._uri = uri
        scoped._schema = document
        scoped.definition_names = frozenset(document.get("$defs", {}))
        return scoped

    def require_schema_references(self, references: Iterable[str]) -> None:
        resolver = self._resources.resolver(self._uri)
        for reference in references:
            resolver.lookup(self.definition_reference(reference))

    def definition_reference(self, name: str) -> str:
        if name in self.definition_names:
            return self._uri + "#/$defs/" + name
        return name

    def validate(self, name: str, payload: JsonValue) -> None:
        self.require_definitions([name])
        self.validate_reference(self._uri + "#/$defs/" + name, payload)

    def definition_schema(self, name: str) -> JsonValue:
        self.require_definitions([name])
        return deepcopy(cast(JsonValue, self._schema["$defs"][name]))

    def validate_reference(self, reference: str, payload: JsonValue) -> None:
        if not self.is_valid_reference(reference, payload):
            # 错误不包含可能敏感的请求正文。
            raise ValueError("输入不符合Schema定义 " + reference)

    def is_valid_reference(self, reference: str, payload: JsonValue) -> bool:
        return self.reference_error(reference, payload) is None

    def reference_error(self, reference: str, payload: JsonValue) -> ValidationError | None:
        self.require_schema_references([reference])
        validator = cast(
            Validator,
            Draft202012Validator(
                {"$ref": reference},
                registry=self._resources,
                format_checker=FormatChecker(),
            ),
        )
        return next(validator.iter_errors(payload), None)

    def decode[T: BaseModel](self, name: str, payload: JsonValue, model: type[T]) -> T:
        self.validate(name, payload)
        return model.model_validate(payload)

    def decode_run_request(self, payload: JsonValue, *, input_schema_ref: str) -> CreateRunRequest:
        self.validate_reference("urn:senly:lld:shared:1.0.0#/$defs/CreateRunRequest", payload)
        request = CreateRunRequest.model_validate(payload)
        self.validate_reference(input_schema_ref, request.input.variables)
        return request

    def decode_wait_decision(
        self,
        payload: JsonValue,
        *,
        question_type: QuestionType | str,
        parameter_hash: str,
        expected_version: str,
        answer_schema_ref: str | None = None,
    ) -> WaitDecisionInput:
        question = QuestionType(question_type)
        self.validate_reference("urn:senly:lld:core:1.0.0#/$defs/WaitDecisionInput", payload)
        request = WaitDecisionInput.model_validate(payload)
        if request.parameter_hash != parameter_hash or request.expected_version != expected_version:
            raise ValueError("人工决定与当前对象的参数版本不一致")
        if question == QuestionType.CONFIRM_ACTION:
            if not isinstance(request.decision, WaitDecision1):
                raise ValueError("动作确认需要APPROVE或REJECT决定")
        else:
            if not isinstance(request.decision, WaitDecision2) or answer_schema_ref is None:
                raise ValueError("信息等待需要ANSWER决定及已绑定的回答Schema")
            self.validate_reference(answer_schema_ref, request.decision.answer)
        return request

    def decode_result(
        self,
        payload: JsonValue,
        *,
        result_ref: str,
        schema_id: str,
        schema_version: str,
    ) -> ControlledResult:
        self.validate_reference("urn:senly:lld:core:1.0.0#/$defs/ControlledResult", payload)
        content = cast(Mapping[str, JsonValue], payload)
        if (
            content["result_ref"] != result_ref
            or content["schema_id"] != schema_id
            or content["schema_version"] != schema_version
        ):
            raise ValueError("受控结果与持久记录的Schema版本或引用不一致")
        self.validate_reference(schema_id, content["content"])
        return ControlledResult.model_validate(payload)

    def validate_definition_content(
        self,
        payload: JsonValue,
        *,
        binding: DefinitionSchemaBinding,
        tool_id: str,
        definition_version: UUID,
        definition_sha256: str,
        content_kind: str,
    ) -> None:
        if (
            binding.tool_id != tool_id
            or binding.definition_version != definition_version
            or binding.definition_sha256 != definition_sha256
        ):
            raise ValueError("Schema绑定与当前定义版本或摘要不一致")
        references = {
            "SOURCE": binding.source_schema_ref,
            "PARAMETERS": binding.parameter_schema_ref,
        }
        if content_kind not in references or references[content_kind] is None:
            raise ValueError("当前定义缺少请求内容的精确Schema绑定")
        self.validate_reference(cast(str, references[content_kind]), payload)

    def decode_step_event_result(self, event: StreamEvent, payload: JsonValue) -> StepResult:
        self.validate_reference(
            "urn:senly:lld:shared:1.0.0#/$defs/StreamEvent", event.model_dump(mode="json")
        )
        if (
            event.event_type
            not in {EventType.step_started, EventType.step_waiting, EventType.step_updated}
            or not isinstance(event.data, EventData3)
            or event.data.resource_type != ResourceType.step
        ):
            raise ValueError("当前事件没有绑定步骤资源")
        result = self.decode_result(
            payload,
            result_ref=event.data.result_ref,
            schema_id="urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
            schema_version="1.0.0",
        )
        step = StepResult.model_validate(result.content)
        if (
            step.environment_id != event.environment_id
            or step.organization_id != event.organization_id
            or step.run_id != event.run_id
            or step.step_id != event.data.object_id
            or step.version != event.data.version
        ):
            raise ValueError("步骤结果与事件范围、对象或版本不一致")
        statuses = {EventType.step_started: "Running", EventType.step_waiting: "Waiting"}
        if event.event_type in statuses and step.status.value != statuses[event.event_type]:
            raise ValueError("步骤结果与开始或等待事件的状态不一致")
        return step

    def decode_message_event_result(
        self, event: StreamEvent, payload: JsonValue, *, content_payload: JsonValue
    ) -> tuple[MessageResult, MessageContent]:
        self.validate_reference(
            "urn:senly:lld:shared:1.0.0#/$defs/StreamEvent", event.model_dump(mode="json")
        )
        if (
            event.event_type not in {EventType.message_updated, EventType.message_completed}
            or not isinstance(event.data, EventData3)
            or event.data.resource_type != ResourceType.message
        ):
            raise ValueError("当前事件没有绑定消息资源")
        result = self.decode_result(
            payload,
            result_ref=event.data.result_ref,
            schema_id="urn:senly:lld:shared:1.0.0#/$defs/MessageResult",
            schema_version="1.0.0",
        )
        message = MessageResult.model_validate(result.content)
        if message.message_id != event.data.object_id:
            raise ValueError("消息结果与事件对象不一致")
        if event.event_type == EventType.message_completed and message.status.value != "Completed":
            raise ValueError("消息结果与完成事件的状态不一致")
        body = self.decode_result(
            content_payload,
            result_ref=message.content_ref,
            schema_id="urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
            schema_version="1.0.0",
        )
        content = MessageContent.model_validate(body.content)
        if (
            content.environment_id != event.environment_id
            or content.organization_id != event.organization_id
            or content.run_id != event.run_id
            or content.message_id != event.data.object_id
            or content.message_version != event.data.version
            or content.next_part_index != message.next_part_index
        ):
            raise ValueError("消息正文与事件范围、对象、版本或增量位置不一致")
        return message, content
