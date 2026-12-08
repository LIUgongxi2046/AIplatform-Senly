from collections.abc import Sequence
from ssl import SSLContext
from typing import Any, cast
from urllib.parse import quote

import httpx2 as httpx
from fastapi import FastAPI
from jsonschema.protocols import Validator as JsonSchemaValidator
from jsonschema.validators import validator_for
from pydantic import SecretStr

from senly.tooling.models import ToolFieldView

INTERNAL_MCP_PATH = "/api/v1/mcp/store"
INTERNAL_TOOLING_ORIGIN = "http://tooling.internal"


def _json_list(value: Any) -> list[Any] | None:
    if isinstance(value, list):
        return cast(list[Any], value)
    return None


def _path_names(path: str) -> list[str]:
    names: list[str] = []
    remainder = path
    while "{" in remainder and "}" in remainder:
        start = remainder.index("{")
        end = remainder.index("}", start)
        names.append(remainder[start + 1 : end])
        remainder = remainder[end + 1 :]
    return names


class ToolingFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class TransportTimeout(Exception):
    pass


class TransportUnavailable(Exception):
    pass


def fill_path(path: str, arguments: dict[str, Any]) -> str:
    result = path
    for name in _path_names(path):
        if name not in arguments:
            raise ToolingFailure(422, "PATH_ARGUMENT_MISSING", "缺少路径参数：" + name)
        value = str(arguments[name])
        if value in {"", ".", ".."} or "/" in value or "\\" in value:
            raise ToolingFailure(422, "PATH_ARGUMENT_INVALID", "路径参数必须是单一片段")
        result = result.replace("{" + name + "}", quote(value, safe=""))
    return result


class ApplicationTransport:
    """通过当前服务的真实路由执行工具调用，网络请求在数据库事务之外。"""

    def __init__(
        self,
        application: FastAPI,
        approved_external_read_urls: Sequence[str] = (),
        approved_external_mcp_urls: Sequence[str] = (),
        ssl_context: SSLContext | None = None,
    ) -> None:
        self.application = application
        self.approved_external_read_urls = self._approved_urls(approved_external_read_urls)
        self.approved_external_mcp_urls = self._approved_urls(approved_external_mcp_urls)
        self.ssl_context = ssl_context

    @staticmethod
    def _approved_urls(raw_urls: Sequence[str]) -> frozenset[httpx.URL]:
        approved: list[httpx.URL] = []
        for raw_url in raw_urls:
            url = httpx.URL(raw_url)
            if (
                url.scheme != "https" or not url.host or url.host == "tooling.internal"
                or url.userinfo or url.query or url.fragment or _path_names(raw_url)
            ):
                raise ValueError("获准工具地址必须是具体的 HTTPS 端点")
            approved.append(url)
        return frozenset(approved)

    def require_destination(self, method: str, raw_url: str, *, mcp: bool = False) -> httpx.URL:
        url = httpx.URL(raw_url)
        if mcp:
            if method == "POST":
                if raw_url in {INTERNAL_MCP_PATH, INTERNAL_TOOLING_ORIGIN + INTERNAL_MCP_PATH}:
                    return httpx.URL(INTERNAL_MCP_PATH)
                if url in self.approved_external_mcp_urls:
                    return url
        else:
            if raw_url.startswith("/") and not raw_url.startswith("//") and not url.host:
                return url
            if method == "GET" and url.copy_with(query=None) in self.approved_external_read_urls:
                return url
        raise ToolingFailure(403, "TOOL_DESTINATION_DENIED", "工具目的地或请求方法未经出站许可")

    async def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        json_body: dict[str, Any] | None,
        *,
        mcp: bool = False,
        delegated_token: SecretStr | None = None,
    ) -> tuple[int, dict[str, Any]]:
        destination = self.require_destination(method, url, mcp=mcp)
        if destination.is_absolute_url:
            outbound_headers = {"Accept": "application/json"}
            if delegated_token is not None:
                outbound_headers["Authorization"] = "Bearer " + delegated_token.get_secret_value()
            if mcp:
                outbound_headers.update({
                    key: value for key, value in headers.items()
                    if key in {"MCP-Protocol-Version", "Mcp-Method", "Mcp-Name"}
                })
            transport_kwargs: dict[str, Any] = {"retries": 0, "trust_env": False}
            if self.ssl_context is not None:
                transport_kwargs["verify"] = self.ssl_context
            async with httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(**transport_kwargs),
                timeout=10.0,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                try:
                    response = await client.request(
                        method, destination, headers=outbound_headers, json=json_body
                    )
                except httpx.TimeoutException as error:
                    raise TransportTimeout("上游请求超时") from error
                except httpx.HTTPError as error:
                    raise TransportUnavailable("上游请求无法建立") from error
        else:
            if delegated_token is not None:
                raise ToolingFailure(403, "OBO_DELEGATION_DENIED", "委托令牌需要获准的外部端点")
            transport = httpx.ASGITransport(app=self.application)
            async with httpx.AsyncClient(
                transport=transport,
                base_url=INTERNAL_TOOLING_ORIGIN,
                timeout=5.0,
                follow_redirects=False,
            ) as client:
                try:
                    response = await client.request(
                        method, destination, headers=headers, json=json_body
                    )
                except httpx.TimeoutException as error:
                    raise TransportTimeout("上游请求超时") from error
                except httpx.HTTPError as error:
                    raise TransportUnavailable("上游请求无法建立") from error
        try:
            payload = response.json()
        except ValueError as error:
            raise TransportUnavailable("上游响应不是JSON") from error
        if not isinstance(payload, dict):
            return response.status_code, {"value": payload}
        return response.status_code, cast(dict[str, Any], payload)


def schema_validator(schema: dict[str, Any]) -> JsonSchemaValidator:
    validator_class = validator_for(schema)
    validator_class.check_schema(schema)
    return validator_class(schema)


def schema_fields(schema: dict[str, Any]) -> list[ToolFieldView]:
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return []
    props = cast(dict[str, Any], properties)
    required = _json_list(schema.get("required"))
    required_names: set[str] = (
        {str(item) for item in required} if required is not None else set()
    )
    fields: list[ToolFieldView] = []
    for name, definition in props.items():
        if not isinstance(definition, dict):
            raise ToolingFailure(409, "TOOL_SCHEMA_UNSUPPORTED", "工具输入定义不是对象")
        field_definition = cast(dict[str, Any], definition)
        constraints: list[str] = []
        if "minLength" in field_definition:
            constraints.append("最小长度 " + str(field_definition["minLength"]))
        if "maxLength" in field_definition:
            constraints.append("最大长度 " + str(field_definition["maxLength"]))
        if "minimum" in field_definition:
            constraints.append("最小值 " + str(field_definition["minimum"]))
        if "maximum" in field_definition:
            constraints.append("最大值 " + str(field_definition["maximum"]))
        if isinstance(field_definition.get("enum"), list):
            constraints.append(
                "取值 " + " / ".join(str(item) for item in field_definition["enum"])
            )
        if field_definition.get("pattern"):
            constraints.append("格式约束")
        fields.append(
            ToolFieldView(
                name=name,
                type=str(field_definition.get("type", "any")),
                required=name in required_names,
                constraint="；".join(constraints) or "按当前输入类型校验",
            )
        )
    return fields
