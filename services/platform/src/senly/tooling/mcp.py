import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from time import perf_counter_ns
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import delete, func, or_, select

from senly.contracts.governance_models import Outcome
from senly.contracts.signing import parameter_digest
from senly.harness.privacy import sanitize
from senly.identity.models import TrustedExecutionContext
from senly.plugins.security import DiscoverySnapshot, ToolDeclaration
from senly.tooling import store
from senly.tooling.models import (
    CallOutcome,
    CapabilityKind,
    Decision,
    McpCallInput,
    McpCallView,
    McpCapabilityView,
    McpDiscoveryView,
    McpScope,
    McpServiceInput,
    McpServiceView,
    McpTransport,
    ResourceReadView,
    ToolCallInput,
    ToolMode,
)
from senly.tooling.service import (
    OUTCOME_LABELS,
    Tooling,
    ToolingFailure,
    TransportTimeout,
    TransportUnavailable,
)

PROTOCOL_VERSIONS = ("2026-07-28", "2025-11-25")
MCP_WRITE_SCOPE_DENIED = "MCP_WRITE_SCOPE_DENIED"
MCP_WRITE_SCOPE_MESSAGE = "当前 MCP 服务只允许读取，不能执行写入工具"

type DelegatedSend = Callable[[SecretStr], Awaitable[dict[str, Any]]]
type GovernedCall = Callable[
    [TrustedExecutionContext, UUID, str, ToolMode, DelegatedSend],
    Awaitable[dict[str, Any] | None],
]


def _as_object(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return None


def _as_list(value: Any) -> list[Any] | None:
    if isinstance(value, list):
        return cast(list[Any], value)
    return None


def _capability_view(row: Any) -> McpCapabilityView:
    arguments = _as_list(row["arguments"])
    return McpCapabilityView(
        kind=CapabilityKind(row["kind"]),
        name=row["name"],
        title=row["title"],
        description=row["description"],
        capability_schema=_as_object(row["schema"]),
        read_only=row["read_only"],
        resource_uri=row["resource_uri"],
        mime_type=row["mime_type"],
        arguments=(
            [str(item) for item in arguments] if arguments is not None else []
        ),
        content=row["content"],
    )


class McpGateway:
    def __init__(self, tooling: Tooling) -> None:
        self.tooling = tooling
        self.engine = tooling.engine
        self.review_discovery: Callable[
            [TrustedExecutionContext, UUID, DiscoverySnapshot], bool
        ] | None = None
        self.governed_call: GovernedCall | None = None

    def _service_row(
        self, context: TrustedExecutionContext, service_id: UUID
    ) -> Any:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            row = (
                connection.execute(
                    select(store.mcp_service).where(
                        store.mcp_service.c.environment_id == str(context.environment_id),
                        store.mcp_service.c.organization_id == str(context.organization_id),
                        store.mcp_service.c.service_id == str(service_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ToolingFailure(404, "MCP_SERVICE_UNAVAILABLE", "当前范围没有对应 MCP 服务")
            return row

    def _default_service(self, context: TrustedExecutionContext) -> Any:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            row = (
                connection.execute(
                    select(store.mcp_service)
                    .where(
                        store.mcp_service.c.environment_id == str(context.environment_id),
                        store.mcp_service.c.organization_id == str(context.organization_id),
                    )
                    .order_by(store.mcp_service.c.created_at)
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ToolingFailure(404, "MCP_SERVICE_UNAVAILABLE", "尚未登记 MCP 服务")
            return row

    def _counts(
        self, context: TrustedExecutionContext, service_id: UUID
    ) -> dict[str, int]:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = connection.execute(
                select(store.mcp_capability.c.kind, func.count())
                .where(
                    store.mcp_capability.c.environment_id == str(context.environment_id),
                    store.mcp_capability.c.organization_id == str(context.organization_id),
                    store.mcp_capability.c.service_id == str(service_id),
                )
                .group_by(store.mcp_capability.c.kind)
            ).all()
            counts = {"Tool": 0, "Resource": 0, "Prompt": 0}
            for kind, count in rows:
                counts[str(kind)] = int(count)
            return counts

    def _service_view(
        self, context: TrustedExecutionContext, row: Any
    ) -> McpServiceView:
        transport = McpTransport(row["transport"])
        scope = McpScope(row["scope"])
        versions = [str(item) for item in row["supported_versions"]]
        return McpServiceView(
            service_id=UUID(row["service_id"]),
            name=row["name"],
            protocol_version=row["protocol_version"],
            transport=transport,
            transport_label=(
                "Streamable HTTP"
                if transport is McpTransport.STREAMABLE_HTTP
                else "stdio"
            ),
            endpoint=row["endpoint"],
            command=row["command"],
            credential_ref=row["credential_ref"],
            scope=scope,
            scope_label="只读工具" if scope is McpScope.READ_ONLY else "逐次确认写入",
            test_role=row["test_role"],
            supported_versions=versions,
            status=row["status"],
            compatible=row["protocol_version"] in versions,
            capability_counts=self._counts(context, UUID(row["service_id"])),
            revision=str(row["revision"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def list_services(self, context: TrustedExecutionContext) -> list[McpServiceView]:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = list(
                connection.execute(
                    select(store.mcp_service)
                    .where(
                        store.mcp_service.c.environment_id == str(context.environment_id),
                        store.mcp_service.c.organization_id == str(context.organization_id),
                    )
                    .order_by(store.mcp_service.c.created_at)
                ).mappings()
            )
        return [self._service_view(context, row) for row in rows]

    def save_service(
        self,
        context: TrustedExecutionContext,
        body: McpServiceInput,
        key: str,
        actor_name: str,
    ) -> McpServiceView:
        if context.action != "mcp.write":
            raise ToolingFailure(403, "MCP_SCOPE_DENIED", "当前请求超出授权动作")
        if body.transport is McpTransport.STREAMABLE_HTTP:
            self.tooling.transport.require_destination("POST", body.endpoint, mcp=True)
        if body.protocol_version not in PROTOCOL_VERSIONS:
            raise ToolingFailure(409, "MCP_PROTOCOL_UNSUPPORTED", "未登记该协议版本")
        if body.protocol_version not in body.supported_versions:
            raise ToolingFailure(
                409, "MCP_PROTOCOL_INCOMPATIBLE", "所选协议版本不在服务端支持范围内"
            )
        digest = parameter_digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            replay = self.tooling.replay(connection, context, "mcp.service", key, digest)
            if replay is not None:
                return self._service_view(
                    context, self._service_row(context, UUID(str(replay["service_id"])))
                )
            row = (
                connection.execute(
                    select(store.mcp_service)
                    .where(
                        store.mcp_service.c.environment_id == str(context.environment_id),
                        store.mcp_service.c.organization_id == str(context.organization_id),
                        store.mcp_service.c.name == body.name,
                    )
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            now = datetime.now(UTC)
            if row is None:
                service_id = str(store.new_id())
                connection.execute(
                    store.mcp_service.insert().values(
                        environment_id=str(context.environment_id),
                        organization_id=str(context.organization_id),
                        service_id=service_id,
                        name=body.name,
                        protocol_version=body.protocol_version,
                        transport=body.transport.value,
                        endpoint=body.endpoint,
                        command=body.command,
                        credential_ref=body.credential_ref,
                        scope=body.scope.value,
                        test_role=body.test_role,
                        supported_versions=body.supported_versions,
                        status="Active",
                        revision=1,
                        created_at=now,
                        created_by=str(context.executor_id),
                        updated_at=now,
                    )
                )
                revision = 1
            else:
                service_id = str(row["service_id"])
                revision = int(row["revision"]) + 1
                connection.execute(
                    store.mcp_service.update()
                    .where(store.mcp_service.c.service_id == service_id)
                    .values(
                        protocol_version=body.protocol_version,
                        transport=body.transport.value,
                        endpoint=body.endpoint,
                        command=body.command,
                        credential_ref=body.credential_ref,
                        scope=body.scope.value,
                        test_role=body.test_role,
                        supported_versions=body.supported_versions,
                        revision=revision,
                        updated_at=now,
                    )
                )
            self.tooling.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="mcp.service.saved",
                object_ref=f"mcp:{service_id}",
                object_version=revision,
                evidence=[f"mcp:{service_id}", f"protocol:{body.protocol_version}"],
                outcome=Outcome.Accepted,
            )
            self.tooling.remember(
                connection,
                context,
                operation="mcp.service",
                key=key,
                digest=digest,
                resource_id=service_id,
                version=revision,
                response={"service_id": service_id},
            )
        return self._service_view(context, self._service_row(context, UUID(service_id)))

    def capabilities(
        self, context: TrustedExecutionContext, service_id: UUID
    ) -> list[McpCapabilityView]:
        self._service_row(context, service_id)
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = connection.execute(
                select(store.mcp_capability)
                .where(
                    store.mcp_capability.c.environment_id == str(context.environment_id),
                    store.mcp_capability.c.organization_id == str(context.organization_id),
                    store.mcp_capability.c.service_id == str(service_id),
                )
                .order_by(store.mcp_capability.c.kind, store.mcp_capability.c.name)
            ).mappings()
            return [_capability_view(row) for row in rows]

    def _rpc(
        self,
        method: str,
        params: dict[str, Any],
        version: str,
        request_id: str,
        *,
        consent: bool = False,
        notify: bool = False,
    ) -> dict[str, Any]:
        payload = dict(params)
        metadata: dict[str, Any] = {
            "io.modelcontextprotocol/protocolVersion": version,
        }
        if consent:
            metadata["io.senly/consent"] = True
        payload["_meta"] = metadata
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": payload}
        if not notify:
            message["id"] = request_id
        return message

    def _headers(
        self, version: str, method: str, name: str, base: dict[str, str]
    ) -> dict[str, str]:
        headers = {
            key: value
            for key, value in base.items()
            if key.lower() in {"authorization", "x-test-actor", "x-test-grants"}
        }
        headers.update(
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "MCP-Protocol-Version": version,
            }
        )
        if version == "2026-07-28":
            headers["Mcp-Method"] = method
            if name:
                headers["Mcp-Name"] = name
        return headers

    async def _send(
        self,
        endpoint: str,
        message: dict[str, Any],
        headers: dict[str, str],
        *,
        delegated_token: SecretStr | None = None,
    ) -> dict[str, Any]:
        try:
            kwargs = {} if delegated_token is None else {"delegated_token": delegated_token}
            status, payload = await self.tooling.transport.request(
                "POST", endpoint, headers, message, mcp=True, **kwargs,
            )
        except TransportTimeout as error:
            raise ToolingFailure(503, "MCP_SERVER_TIMEOUT", "MCP 服务请求超时") from error
        except TransportUnavailable as error:
            raise ToolingFailure(503, "MCP_SERVER_UNAVAILABLE", "MCP 服务不可用") from error
        if delegated_token is not None:
            if not 200 <= status < 300:
                raise ToolingFailure(502, "MCP_DELEGATED_CALL_REJECTED", "MCP 服务拒绝委托请求")
            if delegated_token.get_secret_value() in json.dumps(payload, ensure_ascii=False):
                raise ToolingFailure(502, "MCP_SECRET_ECHO_BLOCKED", "工具响应含受保护的委托凭据")
            payload = cast(dict[str, Any], sanitize(payload))
        if "error" in payload:
            error = payload["error"]
            raise ToolingFailure(
                502,
                "MCP_SERVER_ERROR",
                "MCP 服务拒绝当前调用" if delegated_token is not None else
                "MCP 服务返回错误：" + str(error.get("message", "未知错误")),
            )
        result = _as_object(payload.get("result"))
        if result is None:
            raise ToolingFailure(502, "MCP_INVALID_RESPONSE", "MCP 服务响应缺少 result")
        return result

    async def _list_capabilities(
        self, endpoint: str, version: str, headers: dict[str, str], family: str,
    ) -> list[dict[str, Any]]:
        method = f"{family}/list"
        cursors: set[str] = set()
        params: dict[str, Any] = {}
        entries: list[dict[str, Any]] = []
        for _ in range(100):
            result = await self._send(
                endpoint, self._rpc(method, params, version, "LIST-" + uuid4().hex[:12]),
                self._headers(version, method, "", headers),
            )
            page = _as_list(result.get(family))
            if page is None or any(_as_object(item) is None for item in page):
                raise ToolingFailure(502, "MCP_INVALID_RESPONSE", "MCP 能力清单格式无效")
            entries.extend(cast(list[dict[str, Any]], page))
            cursor = result.get("nextCursor")
            if cursor is None:
                return entries
            if not isinstance(cursor, str) or not cursor or cursor in cursors:
                raise ToolingFailure(502, "MCP_INVALID_CURSOR", "MCP 分页游标无效")
            cursors.add(cursor)
            params = {"cursor": cursor}
        raise ToolingFailure(502, "MCP_DISCOVERY_LIMIT", "MCP 能力发现超过页数上限")

    async def _discovery_metadata(
        self,
        context: TrustedExecutionContext,
        service_id: UUID,
        headers: dict[str, str],
    ) -> tuple[Any, dict[str, Any], dict[str, list[dict[str, Any]]]]:
        row = self._service_row(context, service_id)
        if row["status"] != "Active":
            raise ToolingFailure(403, "MCP_SERVICE_REVOKED", "当前 MCP 服务不可使用")
        if McpTransport(row["transport"]) is McpTransport.STDIO:
            raise ToolingFailure(
                501,
                "MCP_STDIO_UNAVAILABLE",
                "stdio 传输需要本地执行环境，当前服务未启用该执行路径",
            )
        version = row["protocol_version"]
        endpoint = row["endpoint"]
        if version == "2025-11-25":
            initialize = self._rpc(
                "initialize",
                {
                    "protocolVersion": version,
                    "capabilities": {},
                    "clientInfo": {"name": "Senly", "version": "2.0.0"},
                },
                version,
                "INIT-" + uuid4().hex[:12],
            )
            await self._send(
                endpoint, initialize, self._headers(version, "initialize", "", headers)
            )
            notification = self._rpc(
                "notifications/initialized", {}, version, "", notify=True
            )
            await self._send(
                endpoint,
                notification,
                self._headers(version, "notifications/initialized", "", headers),
            )
        server_info: dict[str, Any] = {}
        if version == "2026-07-28":
            initialized = await self._send(
                endpoint,
                self._rpc(
                    "initialize",
                    {
                        "protocolVersion": version,
                        "capabilities": {},
                        "clientInfo": {"name": "Senly", "version": "2.0.0"},
                    },
                    version,
                    "INIT-" + uuid4().hex[:12],
                ),
                self._headers(version, "initialize", "", headers),
            )
            server_info = dict(initialized)
        entries = {
            family: await self._list_capabilities(endpoint, version, headers, family)
            for family in ("tools", "resources", "prompts")
        }
        return row, server_info, entries

    @staticmethod
    def _snapshot(endpoint: str, entries: dict[str, list[dict[str, Any]]]) -> DiscoverySnapshot:
        return DiscoverySnapshot(
            tools=tuple(ToolDeclaration(
                name=item["name"], description=item.get("description", ""),
                input_schema=item["inputSchema"], output_schema=item.get("outputSchema"),
                endpoint=endpoint,
            ) for item in entries["tools"]),
            resources={item["uri"]: item for item in entries["resources"]},
            prompts={item["name"]: item for item in entries["prompts"]},
        )

    async def discover_snapshot(
        self, context: TrustedExecutionContext, service_id: UUID, headers: dict[str, str],
    ) -> DiscoverySnapshot:
        row, _, entries = await self._discovery_metadata(context, service_id, headers)
        return self._snapshot(row["endpoint"], entries)

    async def test_delegated_connection(
        self, context: TrustedExecutionContext, service_id: UUID, token: SecretStr,
    ) -> None:
        row = self._service_row(context, service_id)
        version, endpoint = row["protocol_version"], row["endpoint"]
        method = "tools/list"
        result = await self._send(
            endpoint, self._rpc(method, {}, version, "CHECK-" + uuid4().hex[:12]),
            self._headers(version, method, "", {}), delegated_token=token,
        )
        if not isinstance(result.get("tools"), list):
            raise ToolingFailure(502, "MCP_INVALID_RESPONSE", "MCP 服务响应缺少工具列表")

    def call_metrics(
        self, context: TrustedExecutionContext, service_ids: tuple[UUID, ...],
    ) -> tuple[int, float | None, float | None]:
        relation = store.call_record
        tools = store.tool
        environment = str(context.environment_id)
        organization = str(context.organization_id)
        registered_tools = select(tools.c.tool_id).where(
            tools.c.environment_id == environment, tools.c.organization_id == organization,
            tools.c.mcp_service_id.in_([str(key) for key in service_ids]),
        )
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            count, errors, p95 = connection.execute(select(
                func.count(), func.count().filter(relation.c.outcome == CallOutcome.FAILED.value),
                func.percentile_cont(0.95).within_group(relation.c.duration_ms),
            ).where(
                relation.c.environment_id == environment,
                relation.c.organization_id == organization,
                relation.c.kind == "MCP", or_(relation.c.tool_id.in_(registered_tools),
                    relation.c.tool_id.in_(["MCP-" + key.hex[:8] for key in service_ids])),
            )).one()
        return count, p95, errors / count if count else None

    async def discover(
        self, context: TrustedExecutionContext, service_id: UUID, headers: dict[str, str],
    ) -> McpDiscoveryView:
        if context.action != "mcp.write":
            raise ToolingFailure(403, "MCP_SCOPE_DENIED", "当前请求超出授权动作")
        row, server_info, entries = await self._discovery_metadata(context, service_id, headers)
        endpoint, version = row["endpoint"], row["protocol_version"]
        if self.review_discovery is not None:
            self.review_discovery(context, service_id, self._snapshot(endpoint, entries))
        discovered_at = datetime.now(UTC)
        capabilities: list[dict[str, Any]] = []
        for entry in entries["tools"]:
            capabilities.append(
                {
                    "kind": CapabilityKind.TOOL.value,
                    "name": str(entry.get("name")),
                    "title": str(entry.get("title", entry.get("name"))),
                    "description": str(entry.get("description", "")),
                    "schema": _as_object(entry.get("inputSchema")) or {},
                    "read_only": bool(entry.get("readOnly", False)),
                    "resource_uri": None,
                    "mime_type": None,
                    "arguments": [],
                    "content": None,
                }
            )
        for entry in entries["resources"]:
            capabilities.append(
                {
                    "kind": CapabilityKind.RESOURCE.value,
                    "name": str(entry.get("uri")),
                    "title": str(entry.get("title", entry.get("name"))),
                    "description": str(entry.get("description", "")),
                    "schema": None,
                    "read_only": True,
                    "resource_uri": str(entry.get("uri")),
                    "mime_type": str(entry.get("mimeType", "application/json")),
                    "arguments": [],
                    "content": None,
                }
            )
        for entry in entries["prompts"]:
            name = str(entry.get("name"))
            prompt_arguments = _as_list(entry.get("arguments"))
            arguments = (
                [
                    str(argument.get("name"))
                    for argument in prompt_arguments
                    if _as_object(argument) is not None
                ]
                if prompt_arguments is not None
                else []
            )
            content: str | None = None
            try:
                detail = await self._send(
                    endpoint,
                    self._rpc(
                        "prompts/get",
                        {"name": name, "arguments": {}},
                        version,
                        "PROMPT-" + uuid4().hex[:12],
                    ),
                    self._headers(version, "prompts/get", name, headers),
                )
                messages = detail.get("messages")
                if isinstance(messages, list) and messages:
                    content = json.dumps(messages, ensure_ascii=False)
            except ToolingFailure:
                content = None
            capabilities.append(
                {
                    "kind": CapabilityKind.PROMPT.value,
                    "name": name,
                    "title": str(entry.get("title", name)),
                    "description": str(entry.get("description", "")),
                    "schema": None,
                    "read_only": True,
                    "resource_uri": None,
                    "mime_type": None,
                    "arguments": arguments,
                    "content": content,
                }
            )
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            connection.execute(
                delete(store.mcp_capability).where(
                    store.mcp_capability.c.environment_id == str(context.environment_id),
                    store.mcp_capability.c.organization_id == str(context.organization_id),
                    store.mcp_capability.c.service_id == str(service_id),
                )
            )
            for item in capabilities:
                connection.execute(
                    store.mcp_capability.insert().values(
                        environment_id=str(context.environment_id),
                        organization_id=str(context.organization_id),
                        service_id=str(service_id),
                        kind=item["kind"],
                        name=item["name"],
                        title=item["title"],
                        description=item["description"],
                        schema=item["schema"],
                        read_only=item["read_only"],
                        resource_uri=item["resource_uri"],
                        mime_type=item["mime_type"],
                        arguments=item["arguments"],
                        content=item["content"],
                        discovered_at=discovered_at,
                    )
                )
            self.tooling.write_audit(
                connection,
                context,
                resource_id=service_id,
                event_type="mcp.capabilities.discovered",
                object_ref=f"mcp:{service_id}",
                object_version=int(row["revision"]),
                evidence=[f"mcp:{service_id}", f"capability-count:{len(capabilities)}"],
                outcome=Outcome.Succeeded,
            )
        counts = {"Tool": 0, "Resource": 0, "Prompt": 0}
        for item in capabilities:
            counts[item["kind"]] += 1
        server_name = str(server_info.get("serverInfo", {}).get("name", row["name"]))
        server_version = str(server_info.get("serverInfo", {}).get("version", ""))
        return McpDiscoveryView(
            service_id=service_id,
            protocol_version=version,
            transport=McpTransport(row["transport"]),
            capabilities=self.capabilities(context, service_id),
            counts=counts,
            server_name=server_name,
            server_version=server_version,
            result_ref="MCP-DISCOVERY-" + service_id.hex[:8],
            discovered_at=discovered_at,
        )

    def _read_store_profile(
        self, context: TrustedExecutionContext, service_row: Any, store_id: str
    ) -> ResourceReadView:
        if service_row["test_role"] not in {"运营岗位", "运营主管"}:
            raise ToolingFailure(
                403,
                "MCP_RESOURCE_SCOPE_DENIED",
                "当前调用岗位未获得该门店范围，请先在服务配置中核对调用岗位",
            )
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = list(
                connection.execute(
                    select(store.inventory_snapshot).where(
                        store.inventory_snapshot.c.environment_id
                        == str(context.environment_id),
                        store.inventory_snapshot.c.organization_id
                        == str(context.organization_id),
                        store.inventory_snapshot.c.store_id == store_id,
                    )
                ).mappings()
            )
            if not rows:
                raise ToolingFailure(404, "MCP_RESOURCE_NOT_FOUND", "资源未登记")
            first = rows[0]
            body = {
                "store_id": first["store_id"],
                "name": first["store_name"],
                "organization": "广东运营中心",
                "source_version": first["source_snapshot"],
                "products": [
                    {
                        "product_id": item["product_id"],
                        "product_name": item["product_name"],
                        "unit": item["unit"],
                        "batch": item["batch"],
                        "available": int(item["available"]),
                    }
                    for item in rows
                ],
            }
        return ResourceReadView(
            uri="store://" + store_id + "/profile",
            title=str(first["store_name"]) + "档案",
            mime_type="application/json",
            body=body,
            version=str(first["source_snapshot"]),
            access_note="按当前调用岗位与组织范围读取",
        )

    def read_resource(
        self,
        context: TrustedExecutionContext,
        service_id: UUID,
        uri: str,
    ) -> ResourceReadView:
        if context.action not in {"mcp.invoke", "mcp.write"}:
            raise ToolingFailure(403, "MCP_SCOPE_DENIED", "当前请求超出授权动作")
        service_row = self._service_row(context, service_id)
        if service_row["status"] != "Active":
            raise ToolingFailure(403, "MCP_SERVICE_REVOKED", "当前 MCP 服务不可使用")
        if uri.startswith("store://"):
            parts = uri.split("/")
            if len(parts) < 3:
                raise ToolingFailure(404, "MCP_RESOURCE_NOT_FOUND", "资源地址不正确")
            return self._read_store_profile(context, service_row, parts[2])
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            row = (
                connection.execute(
                    select(store.resource_document).where(
                        store.resource_document.c.environment_id
                        == str(context.environment_id),
                        store.resource_document.c.organization_id
                        == str(context.organization_id),
                        store.resource_document.c.uri == uri,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ToolingFailure(404, "MCP_RESOURCE_NOT_FOUND", "资源未登记")
            return ResourceReadView(
                uri=uri,
                title=row["title"],
                mime_type=row["mime_type"],
                body=row["body"],
                version=row["document_version"],
                access_note="按当前组织范围与文档版本读取",
            )

    async def call(
        self,
        context: TrustedExecutionContext,
        service_id: UUID,
        body: McpCallInput,
        headers: dict[str, str],
        actor_name: str,
    ) -> McpCallView:
        if context.action not in {"mcp.invoke", "mcp.write"}:
            raise ToolingFailure(403, "MCP_SCOPE_DENIED", "当前请求超出授权动作")
        service_row = self._service_row(context, service_id)
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            capability = (
                connection.execute(
                    select(store.mcp_capability).where(
                        store.mcp_capability.c.environment_id == str(context.environment_id),
                        store.mcp_capability.c.organization_id == str(context.organization_id),
                        store.mcp_capability.c.service_id == str(service_id),
                        store.mcp_capability.c.kind == CapabilityKind.TOOL.value,
                        store.mcp_capability.c.name == body.tool,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if capability is None:
                raise ToolingFailure(404, "MCP_TOOL_UNAVAILABLE", "能力清单中没有该工具")
            tool_row = (
                connection.execute(
                    select(store.tool).where(
                        store.tool.c.environment_id == str(context.environment_id),
                        store.tool.c.organization_id == str(context.organization_id),
                        store.tool.c.mcp_service_id == str(service_id),
                        store.tool.c.operation == body.tool,
                    )
                )
                .mappings()
                .one_or_none()
            )
        call_id = store.new_id()
        now = datetime.now(UTC)
        version = service_row["protocol_version"]
        message = self._rpc(
            "tools/call",
            {"name": body.tool, "arguments": body.arguments},
            version,
            "RPC-" + call_id.hex[:12],
            consent=body.consent,
        )
        if tool_row is None:
            raise ToolingFailure(404, "MCP_TOOL_UNBOUND", "工具未绑定当前 MCP 服务")
        tool_mode = ToolMode(tool_row["mode"])
        if self._reject_outside_write_scope(context, service_row, tool_row):
            raise ToolingFailure(403, MCP_WRITE_SCOPE_DENIED, MCP_WRITE_SCOPE_MESSAGE)
        if tool_mode is ToolMode.WRITE and not body.consent:
            response = {
                "jsonrpc": "2.0",
                "id": message["id"],
                "error": {
                    "code": -32001,
                    "message": "创建草稿需要确认本次门店、商品、单位、批次和数量",
                    "data": {"code": "CONFIRMATION_REQUIRED"},
                },
            }
            self._record(
                context,
                call_id=call_id,
                service_id=service_id,
                tool=body.tool,
                decision=Decision.ASK,
                reason="写入工具需要本次确认，未发送 JSON-RPC 请求",
                outcome=CallOutcome.WAITING,
                request=message,
                response=response,
                is_error=True,
                actor_name=actor_name,
                created_at=now,
            )
            return self._call_view(
                context,
                call_id,
                service_id,
                body.tool,
                Decision.ASK,
                "写入工具需要本次确认，未发送 JSON-RPC 请求",
                CallOutcome.WAITING,
                message,
                response,
                True,
                now,
            )
        endpoint = service_row["endpoint"]
        outbound_headers = self._headers(version, "tools/call", body.tool, headers)
        started = perf_counter_ns()

        async def send_with_delegation(token: SecretStr) -> dict[str, Any]:
            return await self._send(endpoint, message, outbound_headers, delegated_token=token)

        response = None
        if self.governed_call is not None:
            response = await self.governed_call(
                context, service_id, endpoint, tool_mode, send_with_delegation,
            )
        if response is None:
            response = await self._send(endpoint, message, outbound_headers)
        is_error = bool(response.get("isError", False))
        decision = Decision.ALLOW
        reason = "本次确认与参数版本一致" if body.consent else "只读工具允许调用"
        if is_error:
            structured = _as_object(response.get("structuredContent"))
            code: Any = None
            if structured is not None:
                error = _as_object(structured.get("error"))
                if error is not None:
                    code = error.get("code")
            if code in {"CONFIRMATION_REQUIRED", "CALL_REJECTED"}:
                decision = Decision.DENY if code == "CALL_REJECTED" else Decision.ASK
                reason = "工具层 CP03 拒绝或要求确认"
        outcome = (
            CallOutcome.REJECTED
            if decision is Decision.DENY
            else CallOutcome.WAITING
            if decision is Decision.ASK
            else CallOutcome.FAILED
            if is_error
            else CallOutcome.SUCCEEDED
        )
        self._record(
            context,
            call_id=call_id,
            service_id=service_id,
            tool=body.tool,
            decision=decision,
            reason=reason,
            outcome=outcome,
            request=message,
            response={"jsonrpc": "2.0", "id": message["id"], "result": response},
            is_error=is_error,
            actor_name=actor_name,
            created_at=now,
            duration_ms=(perf_counter_ns() - started) // 1_000_000,
        )
        return self._call_view(
            context,
            call_id,
            service_id,
            body.tool,
            decision,
            reason,
            outcome,
            message,
            {"jsonrpc": "2.0", "id": message["id"], "result": response},
            is_error,
            now,
        )

    def _reject_outside_write_scope(
        self, context: TrustedExecutionContext, service_row: Any, tool_row: Any
    ) -> bool:
        if (
            McpScope(service_row["scope"]) is not McpScope.READ_ONLY
            or ToolMode(tool_row["mode"]) is not ToolMode.WRITE
        ):
            return False
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            self.tooling.write_audit(
                connection,
                context,
                resource_id=UUID(service_row["service_id"]),
                event_type="mcp.write_scope.denied",
                object_ref=f"mcp:{service_row['service_id']}",
                object_version=int(service_row["revision"]),
                evidence=[f"tool:{tool_row['tool_id']}", MCP_WRITE_SCOPE_DENIED],
                outcome=Outcome.Rejected,
            )
        return True

    def _record(
        self,
        context: TrustedExecutionContext,
        *,
        call_id: UUID,
        service_id: UUID,
        tool: str,
        decision: Decision,
        reason: str,
        outcome: CallOutcome,
        request: dict[str, Any],
        response: dict[str, Any],
        is_error: bool,
        actor_name: str,
        created_at: datetime,
        duration_ms: int | None = None,
    ) -> None:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            row = (
                connection.execute(
                    select(store.tool).where(
                        store.tool.c.environment_id == str(context.environment_id),
                        store.tool.c.organization_id == str(context.organization_id),
                        store.tool.c.operation == tool,
                        store.tool.c.mcp_service_id == str(service_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            tool_id = row["tool_id"] if row is not None else "MCP-" + service_id.hex[:8]
            connection.execute(
                store.call_record.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    call_id=str(call_id),
                    tool_id=tool_id,
                    kind="MCP",
                    decision=decision.value,
                    decision_reason=reason,
                    outcome=outcome.value,
                    http_status=None,
                    parameter_fingerprint=parameter_digest(request),
                    source_version=None,
                    request_revision=None,
                    idempotency_key="MCP-" + call_id.hex,
                    request=request,
                    response=response,
                    is_error=is_error,
                    reused=False,
                    confirmation_ref=None,
                    verification_case=None,
                    actor_id=str(context.executor_id),
                    actor_name=actor_name,
                    created_at=created_at,
                    executed_at=created_at,
                    duration_ms=duration_ms,
                )
            )
            self.tooling.write_audit(
                connection,
                context,
                resource_id=call_id,
                event_type="mcp.call." + outcome.value.lower(),
                object_ref=f"mcp-call:{call_id}",
                object_version=1,
                evidence=[f"mcp:{service_id}", f"tool:{tool}"],
                outcome=(
                    Outcome.Succeeded
                    if outcome is CallOutcome.SUCCEEDED
                    else Outcome.Accepted
                    if outcome is CallOutcome.WAITING
                    else Outcome.Rejected
                ),
            )

    def _call_view(
        self,
        context: TrustedExecutionContext,
        call_id: UUID,
        service_id: UUID,
        tool: str,
        decision: Decision,
        reason: str,
        outcome: CallOutcome,
        request: dict[str, Any],
        response: dict[str, Any] | None,
        is_error: bool,
        created_at: datetime,
    ) -> McpCallView:
        del context
        return McpCallView(
            call_id=call_id,
            service_id=service_id,
            tool=tool,
            decision=decision,
            decision_reason=reason,
            outcome=outcome,
            outcome_label=OUTCOME_LABELS[outcome],
            request=request,
            response=response,
            is_error=is_error,
            created_at=created_at,
        )

    async def handle(
        self,
        context: TrustedExecutionContext,
        message: dict[str, Any],
        version: str,
        headers: dict[str, str],
    ) -> dict[str, Any] | None:
        method = message.get("method")
        request_id = message.get("id")
        params: dict[str, Any] = _as_object(message.get("params")) or {}
        if method == "initialize":
            requested = str(params.get("protocolVersion", version))
            if requested not in PROTOCOL_VERSIONS:
                return _rpc_error(
                    request_id,
                    -32022,
                    "Unsupported protocol version",
                    {"supported": list(PROTOCOL_VERSIONS), "requested": requested},
                )
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": requested,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": True, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": "门店业务 MCP", "version": "1.0.0"},
                },
            }
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"tools": self._server_tools(context)},
            }
        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"resources": self._server_resources(context)},
            }
        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str):
                return _rpc_error(request_id, -32602, "resources/read 缺少 uri")
            service_row = self._default_service(context)
            try:
                resource = self.read_resource(context, UUID(service_row["service_id"]), uri)
            except ToolingFailure as error:
                return _rpc_error(request_id, -32002, error.message)
            text = (
                json.dumps(resource.body, ensure_ascii=False)
                if isinstance(resource.body, dict)
                else resource.body
            )
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "contents": [
                        {
                            "uri": resource.uri,
                            "mimeType": resource.mime_type,
                            "text": text,
                        }
                    ]
                },
            }
        if method == "prompts/list":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"prompts": self._server_prompts(context)},
            }
        if method == "prompts/get":
            name = params.get("name")
            if not isinstance(name, str):
                return _rpc_error(request_id, -32602, "prompts/get 缺少 name")
            with self.engine.begin() as connection:
                self.tooling.scope(connection, context)
                row = (
                    connection.execute(
                        select(store.prompt_template).where(
                            store.prompt_template.c.environment_id
                            == str(context.environment_id),
                            store.prompt_template.c.organization_id
                            == str(context.organization_id),
                            store.prompt_template.c.name == name,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
            if row is None:
                return _rpc_error(request_id, -32003, "提示词未登记")
            arguments = _as_object(params.get("arguments"))
            text = row["content"]
            if arguments is not None:
                for key, value in arguments.items():
                    text = text.replace("{{" + str(key) + "}}", str(value))
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "description": row["description"],
                    "messages": [
                        {"role": "user", "content": {"type": "text", "text": text}}
                    ],
                },
            }
        if method == "tools/call":
            name = params.get("name")
            arguments = _as_object(params.get("arguments"))
            if not isinstance(name, str) or arguments is None:
                return _rpc_error(request_id, -32602, "tools/call 参数不完整")
            metadata = _as_object(params.get("_meta"))
            consent = bool(
                metadata is not None and metadata.get("io.senly/consent") is True
            )
            service_row = self._default_service(context)
            with self.engine.begin() as connection:
                self.tooling.scope(connection, context)
                row = (
                    connection.execute(
                        select(store.tool).where(
                            store.tool.c.environment_id == str(context.environment_id),
                            store.tool.c.organization_id == str(context.organization_id),
                            store.tool.c.operation == name,
                            store.tool.c.mcp_service_id == service_row["service_id"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
            if row is None:
                return _rpc_error(request_id, -32602, "当前服务没有该工具")
            if self._reject_outside_write_scope(context, service_row, row):
                return _rpc_error(
                    request_id, -32001, MCP_WRITE_SCOPE_MESSAGE, {"code": MCP_WRITE_SCOPE_DENIED}
                )
            fingerprint = parameter_digest(arguments)
            approval_ref = None
            if consent and ToolMode(row["mode"]) is ToolMode.WRITE:
                approval_ref = self.tooling.confirmation_ref(fingerprint)
            body = ToolCallInput(
                arguments=arguments,
                source_version=arguments.get("source_snapshot"),
                request_revision=arguments.get("request_revision"),
                idempotency_key=arguments.get(
                    "idempotency_key", "MCP-" + uuid4().hex[:16]
                ),
                approval_ref=approval_ref,
                confirmation=consent,
            )
            call = await self.tooling.call_tool(
                context,
                row["tool_id"],
                body,
                headers,
                kind="MCP",
                actor_name=str(context.executor_id),
            )
            is_error = call.outcome is not CallOutcome.SUCCEEDED
            payload: dict[str, Any] = (
                dict(call.response)
                if call.response is not None
                else {"error": {"code": "CALL_REJECTED", "message": call.decision_reason}}
            )
            result: dict[str, Any] = {
                "content": [
                    {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
                ],
                "structuredContent": payload,
                "isError": is_error,
            }
            if version == "2026-07-28":
                result["resultType"] = "complete"
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        return _rpc_error(request_id, -32601, "未登记的方法")

    def _server_tools(self, context: TrustedExecutionContext) -> list[dict[str, Any]]:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = connection.execute(
                select(store.tool)
                .where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.mcp_service_id.is_not(None),
                    store.tool.c.status == "Enabled",
                )
                .order_by(store.tool.c.tool_id)
            ).mappings()
            return [
                {
                    "name": row["operation"],
                    "title": row["name"],
                    "description": row["resource_scope"],
                    "inputSchema": dict(row["input_schema"]),
                    "readOnly": ToolMode(row["mode"]) is ToolMode.READ,
                }
                for row in rows
            ]

    def _server_resources(self, context: TrustedExecutionContext) -> list[dict[str, Any]]:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            stores = connection.execute(
                select(
                    store.inventory_snapshot.c.store_id,
                    store.inventory_snapshot.c.store_name,
                )
                .where(
                    store.inventory_snapshot.c.environment_id == str(context.environment_id),
                    store.inventory_snapshot.c.organization_id
                    == str(context.organization_id),
                )
                .distinct()
            ).all()
            documents = connection.execute(
                select(store.resource_document).where(
                    store.resource_document.c.environment_id == str(context.environment_id),
                    store.resource_document.c.organization_id == str(context.organization_id),
                )
            ).mappings()
            resources = [
                {
                    "uri": "store://" + store_id + "/profile",
                    "name": "store://" + store_id + "/profile",
                    "title": store_name + "档案",
                    "description": "门店组织、岗位和营业信息",
                    "mimeType": "application/json",
                }
                for store_id, store_name in stores
            ]
            resources.extend(
                {
                    "uri": row["uri"],
                    "name": row["uri"],
                    "title": row["title"],
                    "description": "当前有效的运营制度正文",
                    "mimeType": row["mime_type"],
                }
                for row in documents
            )
            return resources

    def _server_prompts(self, context: TrustedExecutionContext) -> list[dict[str, Any]]:
        with self.engine.begin() as connection:
            self.tooling.scope(connection, context)
            rows = connection.execute(
                select(store.prompt_template).where(
                    store.prompt_template.c.environment_id == str(context.environment_id),
                    store.prompt_template.c.organization_id == str(context.organization_id),
                )
            ).mappings()
            return [
                {
                    "name": row["name"],
                    "title": row["title"],
                    "description": row["description"],
                    "arguments": [
                        {"name": name, "required": True}
                        for name in _as_list(row["arguments"]) or []
                    ],
                }
                for row in rows
            ]


def _rpc_error(
    request_id: Any, code: int, message: str, data: Any | None = None
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}
