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

    name: str = Field(pattern="^[a-z][a-z0-9]*$")
    operation_id: str | None = Field(default=None, pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    input_schema: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    success_status: Literal[200, 201, 202]

    def operation_identifier(self, resource_singular: str) -> str:
        if self.operation_id is not None:
            return self.operation_id
        return self.name + resource_singular


class ResourceRead(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern="^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    operation_id: str = Field(pattern="^[a-z][A-Za-z0-9]*$")
    permission: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    paginated: bool = True
    query_parameters: tuple[ResourceQueryParameter, ...] = ()

    @model_validator(mode="after")
    def require_unique_query_names(self) -> Self:
        names = [parameter.name for parameter in self.query_parameters]
        if len(names) != len(set(names)) or {"id", "cursor", "limit"} & set(names):
            raise ValueError("附属读取查询参数重复或占用保留参数")
        return self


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
    collection_commands: tuple[ResourceCommand, ...] = ()
    dependency_schemas: tuple[Annotated[str, Field(min_length=1)], ...] = ()
    reads: tuple[ResourceRead, ...] = ()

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
        route_names = command_names + [read.name for read in self.reads]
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
        names.extend(
            command.operation_identifier(self.singular) for command in self.collection_commands
        )
        names.extend(read.operation_id for read in self.reads)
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
            references.extend(read.output_schema for read in resource.reads)
            references.extend(
                parameter.schema_ref
                for read in resource.reads
                for parameter in read.query_parameters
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
                        versioned=True,
                        readback=readback,
                        etag=True,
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
                        readback="list" + resource.plural,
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
                paths[detail + "/" + read.name] = {
                    "parameters": path_parameters,
                    "get": _operation(
                        read.operation_id,
                        read.permission,
                        read.output_schema,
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
        operation["parameters"].extend(
            {"$ref": "#/components/parameters/" + name}
            for name in ("IdempotencyKey", "CsrfToken", "Origin")
        )
        operation["x-csrf-required-for-session"] = True
        operation["x-idempotency-scope"] = [
            "environment_id",
            "organization_id",
            "principal_id",
            "operation_id",
            "key",
        ]
    if versioned:
        operation["parameters"].append({"$ref": "#/components/parameters/IfMatch"})
        operation["responses"]["428"] = {"$ref": "#/components/responses/Error"}
    if readback is not None:
        operation["x-required-readback"] = readback
    return operation
