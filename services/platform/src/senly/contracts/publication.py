import hashlib
import json
from collections.abc import Callable, Mapping, Set
from pathlib import Path
from typing import Any, Literal, Self, cast
from uuid import UUID

from jsonschema_path import SchemaPath
from openapi_spec_validator import OpenAPIV31SpecValidator
from pydantic import BaseModel, ConfigDict, Field, model_validator

from senly.contracts.bindings import DefinitionSchemaBinding
from senly.contracts.catalog import ToolCatalog
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi


class ContractArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_id: str = Field(min_length=1)
    kind: Literal["JSON_SCHEMA", "OPENAPI", "TOOL_CATALOG", "RESOURCE_API"]
    path: str = Field(min_length=1)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    generated_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def require_generated_digest(self) -> Self:
        if (self.kind == "RESOURCE_API") != (self.generated_sha256 is not None):
            raise ValueError("资源接口制品必须独立固定生成规范的摘要")
        return self


class ToolSchemaBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_id: str = Field(min_length=1)
    source_schema_ref: str | None = Field(default=None, min_length=1)
    parameter_schema_ref: str | None = Field(default=None, min_length=1)


class ContractBundle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"]
    artifacts: tuple[ContractArtifact, ...] = Field(min_length=1)
    tool_bindings: tuple[ToolSchemaBinding, ...] = ()
    definition_bindings: tuple[DefinitionSchemaBinding, ...] = ()

    @model_validator(mode="after")
    def require_unique_artifacts(self) -> Self:
        identifiers = [artifact.artifact_id for artifact in self.artifacts]
        paths = [artifact.path for artifact in self.artifacts]
        if len(set(identifiers)) != len(identifiers) or len(set(paths)) != len(paths):
            raise ValueError("发布依赖包含重复标识或路径")
        tool_ids = [binding.tool_id for binding in self.tool_bindings]
        if len(set(tool_ids)) != len(tool_ids):
            raise ValueError("发布依赖包含重复工具Schema绑定")
        definitions = [
            (binding.tool_id, binding.definition_version) for binding in self.definition_bindings
        ]
        if len(set(definitions)) != len(definitions):
            raise ValueError("发布依赖包含重复定义版本Schema绑定")
        return self


def verify_publication(
    bundle: ContractBundle,
    root: Path,
    required_operations: Set[str],
    required_tools: Set[str],
    previous: ContractBundle | None = None,
    verified_compatibility: Set[tuple[str, str, str]] = frozenset(),
    required_definitions: Set[tuple[str, UUID]] = frozenset(),
    required_events: Set[str] = frozenset(),
) -> None:
    root = root.resolve()
    documents: dict[str, Mapping[str, Any]] = {}
    artifacts: dict[str, tuple[ContractArtifact, str]] = {}
    schema_documents: dict[str, Mapping[str, Any]] = {}
    resource_apis: list[ResourceApi] = []
    for artifact in bundle.artifacts:
        path = (root / artifact.path).resolve()
        if Path(artifact.path).is_absolute() or not path.is_relative_to(root):
            raise ValueError("发布依赖路径超出当前制品目录")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != artifact.sha256:
            raise ValueError("发布依赖内容摘要不一致 " + artifact.artifact_id)
        parsed: object = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("发布依赖必须为JSON对象 " + artifact.artifact_id)
        document = cast(Mapping[str, Any], parsed)
        if artifact.kind == "RESOURCE_API":
            resource_api = ResourceApi.model_validate(document)
            if resource_api.openapi_digest() != artifact.generated_sha256:
                raise ValueError("生成接口内容摘要不一致 " + artifact.artifact_id)
            resource_apis.append(resource_api)
            document = resource_api.to_openapi()
        uri = path.as_uri()
        if uri in documents:
            raise ValueError("发布依赖重复引用同一文件")
        documents[uri] = document
        artifacts[artifact.artifact_id] = (artifact, uri)
        if artifact.kind == "JSON_SCHEMA":
            schema_documents[uri] = document

    registries: dict[str, SchemaRegistry] = {}
    registry: SchemaRegistry | None = None
    if schema_documents:
        first_uri = next(iter(schema_documents))
        registry = SchemaRegistry(
            schema_documents[first_uri],
            base_uri=first_uri,
            named_dependencies={
                uri: schema for uri, schema in schema_documents.items() if uri != first_uri
            },
        )
    for schema_uri, schema in schema_documents.items():
        if registry is None:
            raise ValueError("发布缺少Schema注册表")
        scoped_registry = registry.for_resource(schema_uri)
        registries[schema_uri] = scoped_registry
        if "$id" in schema:
            registries[schema["$id"]] = scoped_registry
            if schema["$id"] in documents and documents[schema["$id"]] is not schema:
                raise ValueError("Schema标识与其他制品地址冲突")
            documents[schema["$id"]] = schema

    if resource_apis:
        if not registries:
            raise ValueError("发布缺少资源Schema")
        registry = next(iter(registries.values()))
        for resource_api in resource_apis:
            resource_api.verify_schemas(registry)

    def registered_document(uri: str) -> Mapping[str, Any]:
        # 引用只能读取已经核验摘要的制品内容。
        return documents[uri]

    handlers: dict[str, Callable[[str], Mapping[str, Any]]] = dict.fromkeys(
        ("http", "https", "file", "urn", "ftp", "data", ""), registered_document
    )
    operations: set[str] = set()
    routes: set[tuple[str, str]] = set()
    tools: set[str] = set()
    bindings = {binding.tool_id: binding for binding in bundle.tool_bindings}
    versioned_tools = {tool_id for tool_id, _version in required_definitions}
    for artifact, uri in artifacts.values():
        document = documents[uri]
        if artifact.kind == "TOOL_CATALOG":
            catalog = ToolCatalog.model_validate(document)
            if catalog.schema_id not in registries:
                raise ValueError("发布缺少工具Schema " + catalog.schema_id)
            catalog.verify_schemas(registries[catalog.schema_id])
            for tool in catalog.tools:
                if tool.tool_id in tools:
                    raise ValueError("发布工具标识重复 " + tool.tool_id)
                tools.add(tool.tool_id)
                if tool.tool_id in required_tools and tool.tool_id not in versioned_tools:
                    binding = bindings.get(tool.tool_id)
                    if "REGISTERED_SOURCE_SCHEMA" in tool.extra_validation:
                        if binding is None or binding.source_schema_ref is None:
                            raise ValueError("发布缺少源字段Schema " + tool.tool_id)
                    if "REGISTERED_PARAMETER_SCHEMA" in tool.extra_validation:
                        if binding is None or binding.parameter_schema_ref is None:
                            raise ValueError("发布缺少动作参数Schema " + tool.tool_id)
                    if binding is not None:
                        references = [binding.source_schema_ref, binding.parameter_schema_ref]
                        registries[catalog.schema_id].require_schema_references(
                            reference for reference in references if reference is not None
                        )
        elif artifact.kind in {"OPENAPI", "RESOURCE_API"}:
            specification = SchemaPath.from_dict(document, base_uri=uri, handlers=handlers)
            OpenAPIV31SpecValidator(specification).validate()
            for path_key, path_item in (specification / "paths").items():
                path = cast(str, path_key)
                for method, operation in path_item.items():
                    if method not in {
                        "get",
                        "post",
                        "patch",
                        "put",
                        "delete",
                        "head",
                        "options",
                        "trace",
                    }:
                        continue
                    identifier = (operation / "operationId").read_str()
                    permission = (operation / "x-permission").read_str()
                    if not identifier.strip() or not permission.strip():
                        raise ValueError("发布接口缺少operation_id或权限声明")
                    if identifier in operations:
                        raise ValueError("发布operation_id重复 " + identifier)
                    route = (path, method)
                    if route in routes:
                        raise ValueError("发布接口路径与方法重复 " + path + " " + method)
                    operations.add(identifier)
                    routes.add(route)

    missing_operations = required_operations - operations
    missing_tools = required_tools - tools
    if missing_operations or missing_tools:
        raise ValueError(
            "发布缺少必要接口或工具 " + ", ".join(sorted(missing_operations | missing_tools))
        )
    if required_events:
        shared_uri = "urn:senly:lld:shared:1.0.0"
        if "streamRun" not in operations or shared_uri not in registries:
            raise ValueError("发布事件需要streamRun及共享Schema")
        registries[shared_uri].require_stream_events(required_events)
    if set(bindings) - required_tools:
        raise ValueError("发布包含当前范围以外的工具Schema绑定")

    definition_bindings = {
        (binding.tool_id, binding.definition_version): binding
        for binding in bundle.definition_bindings
    }
    if required_definitions - definition_bindings.keys():
        raise ValueError("发布缺少当前工具定义版本的精确Schema绑定")
    for (tool_id, _version), binding in definition_bindings.items():
        if tool_id not in tools:
            raise ValueError("定义版本绑定引用未登记工具 " + tool_id)
        if registry is None:
            raise ValueError("发布缺少定义版本Schema注册表")
        registry.require_schema_references(
            reference
            for reference in (binding.source_schema_ref, binding.parameter_schema_ref)
            if reference is not None
        )
        if tool_id == "query_business_object" and binding.source_schema_ref is None:
            raise ValueError("业务对象定义缺少精确源字段Schema")
        if tool_id == "prepare_action" and binding.parameter_schema_ref is None:
            raise ValueError("业务动作定义缺少精确参数Schema")

    if previous is not None:
        current = {artifact.artifact_id: artifact for artifact in bundle.artifacts}
        for old in previous.artifacts:
            if old.artifact_id not in current:
                raise ValueError("发布缺少原版本依赖 " + old.artifact_id)
            new = current[old.artifact_id]
            if old.kind != new.kind:
                raise ValueError("发布依赖类型发生变化 " + old.artifact_id)
            if old.sha256 != new.sha256:
                evidence_key = (old.artifact_id, old.sha256, new.sha256)
                if evidence_key not in verified_compatibility:
                    raise ValueError("发布缺少相应版本兼容证据 " + old.artifact_id)
            if old.generated_sha256 != new.generated_sha256:
                generated_key = (
                    old.artifact_id + ".openapi",
                    cast(str, old.generated_sha256),
                    cast(str, new.generated_sha256),
                )
                if generated_key not in verified_compatibility:
                    raise ValueError("发布缺少生成接口兼容证据 " + old.artifact_id)
        for old_binding in previous.tool_bindings:
            new_binding = bindings.get(old_binding.tool_id)
            if new_binding is None:
                raise ValueError("发布缺少原工具Schema绑定 " + old_binding.tool_id)
            if old_binding != new_binding:
                old_digest = hashlib.sha256(old_binding.model_dump_json().encode()).hexdigest()
                new_digest = hashlib.sha256(new_binding.model_dump_json().encode()).hexdigest()
                binding_key = ("tool:" + old_binding.tool_id, old_digest, new_digest)
                if binding_key not in verified_compatibility:
                    raise ValueError("发布缺少工具Schema绑定兼容证据 " + old_binding.tool_id)
        for old_definition in previous.definition_bindings:
            key = (old_definition.tool_id, old_definition.definition_version)
            new_definition = definition_bindings.get(key)
            if new_definition is None:
                raise ValueError("发布缺少原定义版本Schema绑定")
            if old_definition != new_definition:
                compatibility_key = (
                    old_definition.tool_id + ":" + str(old_definition.definition_version),
                    hashlib.sha256(old_definition.model_dump_json().encode()).hexdigest(),
                    hashlib.sha256(new_definition.model_dump_json().encode()).hexdigest(),
                )
                if compatibility_key not in verified_compatibility:
                    raise ValueError("发布缺少定义版本Schema绑定兼容证据")
