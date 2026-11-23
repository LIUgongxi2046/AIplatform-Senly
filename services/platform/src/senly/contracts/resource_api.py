import hashlib
import json
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from senly.contracts.registry import SchemaRegistry


class ResourceQueryParameter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9_]*$")
    schema_ref: str = Field(min_length=1)
    required: bool = False


class ResourceCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    input_schema: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    success_status: Literal[200, 201, 202]
    versioned: bool = True
    readback_operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")

    def operation_identifier(self, resource_singular: str) -> str:
        if self.operation_id is not None:
            return self.operation_id
        return self.name + resource_singular


class ResourcePreview(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    input_schema: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)


class ResourceReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    input_schema: str = Field(min_length=1)
    output_schema: str | None = Field(default=None, min_length=1)
    readback_operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")


class ResourceRead(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    paginated: bool = True
    query_parameters: tuple[ResourceQueryParameter, ...] = ()
    item_parameter: ResourceQueryParameter | None = None
    replacement: ResourceReplacement | None = None

    @model_validator(mode="after")
    def require_unique_query_names(self) -> Self:
        names = [parameter.name for parameter in self.query_parameters]
        if len(names) != len(set(names)) or {"id", "cursor", "limit"} & set(names):
            raise ValueError("附属读取查询参数重复或占用保留参数")
        item = self.item_parameter
        if item is not None and (
            not item.required or item.name in {"id", "cursor", "limit", *names} or self.paginated
        ):
            raise ValueError("附属对象读取需要独立必填路径参数并关闭分页")
        if self.replacement is not None and self.paginated:
            raise ValueError("附属对象更新需要关闭分页")
        return self


class ResourceStream(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    event_schema: str = Field(min_length=1)
    event_name: str = Field(pattern="^[a-z][a-z0-9_.-]*$")
    last_event_id_schema: str = Field(min_length=1)
    query_parameters: tuple[ResourceQueryParameter, ...] = ()

    @model_validator(mode="after")
    def require_unique_query_names(self) -> Self:
        names = [parameter.name for parameter in self.query_parameters]
        if len(names) != len(set(names)):
            raise ValueError("流式读取的查询参数名称重复")
        return self


class ResourceCollectionRead(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*$")
    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    content_operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")
    content_permission: str | None = Field(default=None, min_length=1)
    content_schema: str | None = Field(default=None, min_length=1)
    lookup_operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")
    lookup_permission: str | None = Field(default=None, min_length=1)
    lookup_query_parameter: ResourceQueryParameter | None = None

    @model_validator(mode="after")
    def require_complete_content_read(self) -> Self:
        fields = (self.content_operation_id, self.content_permission, self.content_schema)
        if any(field is None for field in fields) and not all(field is None for field in fields):
            raise ValueError("集合读取的内容下载需要同时登记operation_id、权限与Schema")
        lookup = (self.lookup_operation_id, self.lookup_permission, self.lookup_query_parameter)
        if any(field is None for field in lookup) and not all(field is None for field in lookup):
            raise ValueError("集合原请求查询需要同时登记operation_id、权限与查询参数")
        parameter = self.lookup_query_parameter
        if parameter is not None and (
            not parameter.required or parameter.name in {"id", "cursor", "limit"}
        ):
            raise ValueError("集合原请求查询需要独立且必填的查询参数")
        return self

    def content_read(self) -> tuple[str, str, str] | None:
        if self.content_operation_id is None:
            return None
        if self.content_permission is None or self.content_schema is None:
            raise ValueError("集合读取的内容下载缺少权限或Schema")
        return (self.content_operation_id, self.content_permission, self.content_schema)

    def lookup_read(self) -> tuple[str, str, ResourceQueryParameter] | None:
        if self.lookup_operation_id is None:
            return None
        if self.lookup_permission is None or self.lookup_query_parameter is None:
            raise ValueError("集合原请求查询缺少权限或查询参数")
        return (self.lookup_operation_id, self.lookup_permission, self.lookup_query_parameter)


class ResourceDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    singular: str = Field(pattern="^[A-Z][A-Za-z0-9]*$")
    plural: str = Field(pattern="^[A-Z][A-Za-z0-9]*$")
    permission_prefix: str = Field(pattern="^[a-z][a-z0-9_]*$")
    view_schema: str = Field(min_length=1)
    page_schema: str = Field(min_length=1)
    create_schema: str | None = Field(default=None, min_length=1)
    patch_schema: str | None = Field(default=None, min_length=1)
    patch_permission_action: Literal["update_draft", "update"] = "update_draft"
    query_parameters: tuple[ResourceQueryParameter, ...] = ()
    detail_query_parameters: tuple[ResourceQueryParameter, ...] = ()
    commands: tuple[ResourceCommand, ...] = ()
    previews: tuple[ResourcePreview, ...] = ()
    collection_commands: tuple[ResourceCommand, ...] = ()
    dependency_schemas: tuple[Annotated[str, Field(min_length=1)], ...] = ()
    reads: tuple[ResourceRead, ...] = ()
    collection_reads: tuple[ResourceCollectionRead, ...] = ()
    streams: tuple[ResourceStream, ...] = ()

    @model_validator(mode="after")
    def require_unique_names(self) -> Self:
        query_names = [parameter.name for parameter in self.query_parameters]
        detail_names = [parameter.name for parameter in self.detail_query_parameters]
        command_names = [command.name for command in self.commands]
        collection_names = [command.name for command in self.collection_commands]
        if len(collection_names) != len(set(collection_names)):
            raise ValueError("目录命令名称重复")
        if len(query_names) != len(set(query_names)) or {"cursor", "limit"} & set(query_names):
            raise ValueError("资源查询参数重复或占用分页参数")
        if len(detail_names) != len(set(detail_names)) or {"id", "cursor", "limit"} & set(
            detail_names
        ):
            raise ValueError("资源详情查询参数重复或占用保留参数")
        if len(command_names) != len(set(command_names)):
            raise ValueError("资源命令名称重复")
        route_names = (
            command_names
            + [preview.name for preview in self.previews]
            + [read.name for read in self.reads]
            + [read.name for read in self.collection_reads]
            + [stream.name for stream in self.streams]
        )
        if len(route_names) != len(set(route_names)):
            raise ValueError("资源附属路径重复")
        return self

    def operation_ids(self) -> tuple[str, ...]:
        names = ["list" + self.plural, "get" + self.singular]
        if self.create_schema is not None:
            names.append("create" + self.singular)
        if self.patch_schema is not None:
            names.append("update" + self.singular)
        names.extend(command.operation_identifier(self.singular) for command in self.commands)
        names.extend(preview.operation_id for preview in self.previews)
        names.extend(
            command.operation_identifier(self.singular) for command in self.collection_commands
        )
        names.extend(read.operation_id for read in self.reads)
        names.extend(
            read.replacement.operation_id for read in self.reads if read.replacement is not None
        )
        names.extend(stream.operation_id for stream in self.streams)
        for read in self.collection_reads:
            names.append(read.operation_id)
            if read.content_operation_id is not None:
                names.append(read.content_operation_id)
            if read.lookup_operation_id is not None:
                names.append(read.lookup_operation_id)
        return tuple(names)


class ResourceApi(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"]
    title: str = Field(min_length=1)
    resources: tuple[ResourceDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_resources_and_operations(self) -> Self:
        names = [resource.name for resource in self.resources]
        identifiers = [name for resource in self.resources for name in resource.operation_ids()]
        if len(names) != len(set(names)) or len(identifiers) != len(set(identifiers)):
            raise ValueError("资源目录包含重复路径或operation_id")
        write_identifiers = {
            command.operation_identifier(resource.singular)
            for resource in self.resources
            for command in (*resource.commands, *resource.collection_commands)
        }
        write_identifiers.update(
            "create" + resource.singular
            for resource in self.resources
            if resource.create_schema is not None
        )
        write_identifiers.update(
            "update" + resource.singular
            for resource in self.resources
            if resource.patch_schema is not None
        )
        write_identifiers.update(
            read.replacement.operation_id for resource in self.resources for read in resource.reads
            if read.replacement is not None
        )
        read_identifiers = set(identifiers) - write_identifiers
        if any(
            item.readback_operation_id is not None
            and item.readback_operation_id not in read_identifiers
            for resource in self.resources for item in (
                *resource.commands, *resource.collection_commands,
                *(read.replacement for read in resource.reads if read.replacement is not None),
            )
        ):
            raise ValueError("资源命令回读operation_id必须引用已登记的读取操作")
        return self

    def verify_schemas(self, registry: SchemaRegistry) -> None:
        for resource in self.resources:
            references = [resource.view_schema, resource.page_schema]
            references.extend(resource.dependency_schemas)
            references.extend(
                reference
                for reference in (resource.create_schema, resource.patch_schema)
                if reference is not None
            )
            references.extend(parameter.schema_ref for parameter in resource.query_parameters)
            references.extend(
                parameter.schema_ref for parameter in resource.detail_query_parameters
            )
            references.extend(
                reference
                for command in (*resource.commands, *resource.collection_commands)
                for reference in (command.input_schema, command.output_schema)
            )
            references.extend(
                reference for preview in resource.previews
                for reference in (preview.input_schema, preview.output_schema)
            )
            references.extend(read.output_schema for read in resource.reads)
            references.extend(
                reference
                for read in resource.reads
                if read.replacement is not None
                for reference in (read.replacement.input_schema, read.replacement.output_schema)
                if reference is not None
            )
            references.extend(
                read.item_parameter.schema_ref
                for read in resource.reads
                if read.item_parameter is not None
            )
            references.extend(
                reference
                for stream in resource.streams
                for reference in (stream.event_schema, stream.last_event_id_schema)
            )
            references.extend(
                parameter.schema_ref
                for stream in resource.streams
                for parameter in stream.query_parameters
            )
            references.extend(
                reference
                for collection_read in resource.collection_reads
                for reference in (collection_read.output_schema, collection_read.content_schema)
                if reference is not None
            )
            references.extend(
                parameter.schema_ref
                for read in resource.reads
                for parameter in read.query_parameters
            )
            references.extend(
                read.lookup_query_parameter.schema_ref
                for read in resource.collection_reads
                if read.lookup_query_parameter is not None
            )
            registry.require_schema_references(references)

    def openapi_digest(self) -> str:
        content = json.dumps(
            self.to_openapi(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(content).hexdigest()

    def to_openapi(self) -> dict[str, Any]:
        paths: dict[str, Any] = {}
        for resource in self.resources:
            collection = "/api/v1/" + resource.name
            detail = collection + "/{id}"
            readback = "get" + resource.singular
            path_parameters = [{"$ref": "#/components/parameters/Id"}]
            query_parameters = [
                {"$ref": "#/components/parameters/Cursor"},
                {"$ref": "#/components/parameters/Limit"},
                *(
                    {
                        "name": parameter.name,
                        "in": "query",
                        "required": parameter.required,
                        "schema": {"$ref": parameter.schema_ref},
                    }
                    for parameter in resource.query_parameters
                ),
            ]
            paths[collection] = {
                "get": _operation(
                    "list" + resource.plural,
                    resource.permission_prefix + ".read",
                    resource.page_schema,
                    parameters=query_parameters,
                )
            }
            paths[detail] = {
                "parameters": path_parameters,
                "get": _operation(
                    readback,
                    resource.permission_prefix + ".read",
                    resource.view_schema,
                    parameters=[
                        {
                            "name": parameter.name,
                            "in": "query",
                            "required": parameter.required,
                            "schema": {"$ref": parameter.schema_ref},
                        }
                        for parameter in resource.detail_query_parameters
                    ],
                    etag=True,
                ),
            }
            if resource.create_schema is not None:
                paths[collection]["post"] = _operation(
                    "create" + resource.singular,
                    resource.permission_prefix + ".create",
                    resource.view_schema,
                    input_schema=resource.create_schema,
                    success_status=201,
                    readback=readback,
                    etag=True,
                )
            if resource.patch_schema is not None:
                paths[detail]["patch"] = _operation(
                    "update" + resource.singular,
                    resource.permission_prefix + "." + resource.patch_permission_action,
                    resource.view_schema,
                    input_schema=resource.patch_schema,
                    versioned=True,
                    readback=readback,
                    etag=True,
                )
            for command in resource.commands:
                paths[detail + "/" + command.name] = {
                    "parameters": path_parameters,
                    "post": _operation(
                        command.operation_identifier(resource.singular),
                        command.permission,
                        command.output_schema,
                        input_schema=command.input_schema,
                        success_status=command.success_status,
                        versioned=command.versioned,
                        readback=command.readback_operation_id or readback,
                        etag=command.versioned,
                    ),
                }
            for preview in resource.previews:
                paths[detail + "/" + preview.name] = {
                    "parameters": path_parameters,
                    "post": _operation(
                        preview.operation_id,
                        preview.permission,
                        preview.output_schema,
                        input_schema=preview.input_schema,
                        idempotent=False,
                    ),
                }
            for command in resource.collection_commands:
                paths[collection + "/" + command.name] = {
                    "post": _operation(
                        command.operation_identifier(resource.singular),
                        command.permission,
                        command.output_schema,
                        input_schema=command.input_schema,
                        success_status=command.success_status,
                        readback=command.readback_operation_id or "list" + resource.plural,
                    ),
                }
            for read in resource.reads:
                read_parameters = (
                    [
                        {"$ref": "#/components/parameters/Cursor"},
                        {"$ref": "#/components/parameters/Limit"},
                    ]
                    if read.paginated
                    else []
                )
                read_path = detail + "/" + read.name
                read_path_parameters: list[dict[str, Any]] = list(path_parameters)
                if read.item_parameter is not None:
                    item = read.item_parameter
                    read_path += "/{" + item.name + "}"
                    read_path_parameters.append(
                        {
                            "name": item.name,
                            "in": "path",
                            "required": True,
                            "schema": {"$ref": item.schema_ref},
                        }
                    )
                paths[read_path] = {
                    "parameters": read_path_parameters,
                    "get": _operation(
                        read.operation_id,
                        read.permission,
                        read.output_schema,
                        etag=read.replacement is not None,
                        parameters=[
                            *read_parameters,
                            *(
                                {
                                    "name": parameter.name,
                                    "in": "query",
                                    "required": parameter.required,
                                    "schema": {"$ref": parameter.schema_ref},
                                }
                                for parameter in read.query_parameters
                            ),
                        ],
                    ),
                }
                if read.replacement is not None:
                    paths[read_path]["put"] = _operation(
                        read.replacement.operation_id,
                        read.replacement.permission,
                        read.replacement.output_schema or read.output_schema,
                        input_schema=read.replacement.input_schema,
                        versioned=True,
                        readback=read.replacement.readback_operation_id or read.operation_id,
                        etag=True,
                    )
            for stream in resource.streams:
                operation = _operation(
                    stream.operation_id,
                    stream.permission,
                    stream.event_schema,
                    parameters=[
                        {
                            "name": "Last-Event-ID",
                            "in": "header",
                            "required": False,
                            "schema": {"$ref": stream.last_event_id_schema},
                        },
                        *(
                            {
                                "name": parameter.name,
                                "in": "query",
                                "required": parameter.required,
                                "schema": {"$ref": parameter.schema_ref},
                            }
                            for parameter in stream.query_parameters
                        ),
                    ],
                )
                operation["responses"]["200"]["content"] = {
                    "text/event-stream": {
                        "schema": {"type": "string"},
                        "x-event-schema": {"$ref": stream.event_schema},
                        "x-event-name": stream.event_name,
                    }
                }
                paths[collection + "/" + stream.name] = {"get": operation}
            for collection_read in resource.collection_reads:
                if (lookup := collection_read.lookup_read()) is not None:
                    operation_id, permission, parameter = lookup
                    lookup_path = collection + "/" + collection_read.name
                    paths.setdefault(lookup_path, {})["get"] = _operation(
                        operation_id,
                        permission,
                        collection_read.output_schema,
                        parameters=[
                            {
                                "name": parameter.name,
                                "in": "query",
                                "required": True,
                                "schema": {"$ref": parameter.schema_ref},
                            }
                        ],
                    )
                status_path = collection + "/" + collection_read.name + "/{id}"
                paths[status_path] = {
                    "parameters": path_parameters,
                    "get": _operation(
                        collection_read.operation_id,
                        collection_read.permission,
                        collection_read.output_schema,
                    ),
                }
                if (content := collection_read.content_read()) is not None:
                    operation_id, permission, output_schema = content
                    paths[status_path + "/content"] = {
                        "parameters": path_parameters,
                        "get": _operation(operation_id, permission, output_schema),
                    }
        return {
            "openapi": "3.1.0",
            "info": {"title": self.title, "version": self.schema_version},
            "security": [{"session": []}, {"delegatedToken": []}],
            "paths": paths,
            "components": {
                "securitySchemes": {
                    "session": {"type": "apiKey", "in": "cookie", "name": "senly_session"},
                    "delegatedToken": {"type": "http", "scheme": "bearer"},
                },
                "parameters": {
                    "Id": {
                        "name": "id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid"},
                    },
                    "Cursor": {
                        "name": "cursor",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string", "minLength": 1},
                    },
                    "Limit": {
                        "name": "limit",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                    },
                    "IfMatch": {
                        "name": "If-Match",
                        "in": "header",
                        "required": True,
                        "schema": {"type": "string", "pattern": r'^"[1-9][0-9]*"$'},
                    },
                    "IdempotencyKey": {
                        "name": "Idempotency-Key",
                        "in": "header",
                        "required": True,
                        "schema": {"type": "string", "minLength": 1, "maxLength": 128},
                    },
                    "CsrfToken": {
                        "name": "X-CSRF-Token",
                        "in": "header",
                        "required": False,
                        "description": "Cookie身份的写入请求必须提供并验证",
                        "schema": {"type": "string", "minLength": 1},
                    },
                    "Origin": {
                        "name": "Origin",
                        "in": "header",
                        "required": False,
                        "description": "Cookie身份的写入请求必须验证来源",
                        "schema": {"type": "string", "format": "uri"},
                    },
                },
                "responses": {
                    "Error": {
                        "description": "请求未满足当前输入、授权、版本或依赖条件",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "$ref": "urn:senly:lld:shared:1.0.0#/$defs/ErrorEnvelope"
                                }
                            }
                        },
                    }
                },
            },
        }


def _operation(
    identifier: str,
    permission: str,
    output_schema: str,
    *,
    parameters: list[dict[str, Any]] | None = None,
    input_schema: str | None = None,
    success_status: int = 200,
    versioned: bool = False,
    readback: str | None = None,
    etag: bool = False,
    idempotent: bool = True,
) -> dict[str, Any]:
    success: dict[str, Any] = {
        "description": "当前范围内的资源或已提交命令结果",
        "content": {"application/json": {"schema": {"$ref": output_schema}}},
    }
    if etag:
        success["headers"] = {"ETag": {"schema": {"type": "string", "pattern": r'^"[1-9][0-9]*"$'}}}
    responses = {
        code: {"$ref": "#/components/responses/Error"}
        for code in ("400", "401", "403", "404", "409", "410", "422", "429", "503", "default")
    }
    operation: dict[str, Any] = {
        "operationId": identifier,
        "x-permission": permission,
        "parameters": list(parameters) if parameters is not None else [],
        "responses": {str(success_status): success, **responses},
    }
    if input_schema is not None:
        operation["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": {"$ref": input_schema}}},
        }
        header_names = ("IdempotencyKey", "CsrfToken", "Origin") if idempotent else (
            "CsrfToken", "Origin",
        )
        operation["parameters"].extend(
            {"$ref": "#/components/parameters/" + name}
            for name in header_names
        )
        operation["x-csrf-required-for-session"] = True
        if idempotent:
            operation["x-idempotency-scope"] = [
                "environment_id", "organization_id", "principal_id", "operation_id", "key",
            ]
    if versioned:
        operation["parameters"].append({"$ref": "#/components/parameters/IfMatch"})
        operation["responses"]["428"] = {"$ref": "#/components/responses/Error"}
    if readback is not None:
        operation["x-required-readback"] = readback
    return operation
