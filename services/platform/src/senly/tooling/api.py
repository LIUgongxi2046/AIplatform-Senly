from collections.abc import Callable
from ssl import SSLContext
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.tooling import store
from senly.tooling.access_grant_consumer import AccessGrantConsumer
from senly.tooling.mcp import PROTOCOL_VERSIONS, McpGateway
from senly.tooling.models import (
    ApiDetailView,
    ApiDocumentView,
    ApiPage,
    ApiRegistrationInput,
    ApiVersionView,
    CallView,
    ContractCheckInput,
    ContractCheckView,
    InventoryQueryInput,
    JsonRpcMessage,
    McpCallInput,
    McpCallView,
    McpCapabilityView,
    McpDiscoveryView,
    McpServiceInput,
    McpServiceView,
    ResourceReadInput,
    ResourceReadView,
    ToolCallInput,
    ToolDetailView,
    ToolPage,
    ToolPolicyInput,
    ToolRegistrationInput,
    ToolSchemaInput,
    VerificationReport,
)
from senly.tooling.service import ApplicationTransport, Tooling, ToolingFailure

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]
ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]


def install_tooling(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    openapi_provider: Callable[[], dict[str, Any]] | None = None,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    mode: str = "SIMULATED",
    ensure_tables: bool = False,
    grant_consumer: AccessGrantConsumer | None = None,
    approved_external_read_urls: tuple[str, ...] = (),
    approved_external_mcp_urls: tuple[str, ...] = (),
    external_ssl_context: SSLContext | None = None,
) -> Tooling:
    if not isinstance(engine, Engine):
        raise TypeError("tooling 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    tooling = Tooling(
        engine,
        audit,
        policies,
        openapi_provider or (lambda: application.openapi()),
        ApplicationTransport(
            application, approved_external_read_urls, approved_external_mcp_urls,
            ssl_context=external_ssl_context,
        ),
        mode,
        grant_consumer,
    )
    gateway = McpGateway(tooling)
    application.state.mcp_gateway = gateway
    router = APIRouter()

    def name_of(identity: AuthenticatedIdentity) -> str:
        if display_name is not None:
            return display_name(identity)
        return str(identity.principal_id)

    @application.exception_handler(ToolingFailure)
    async def tooling_failure(request: Request, error: ToolingFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code in {502, 503, 501}:
            action = RecoveryAction.CONTACT_OWNER
        envelope = ErrorEnvelope(
            code=error.code,
            request_id=request.state.request_id,
            message=error.message,
            recovery_action=action,
            retryable=False,
            related_refs=[],
        )
        return JSONResponse(envelope.model_dump(mode="json"), status_code=error.status_code)

    def context_for(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None,
        cookie: str | None,
        resource: UUID,
        action: str,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del cookie
        authenticated, context = authorize(request, resource, action, credentials)
        if context.action != action:
            raise ToolingFailure(403, "TOOLING_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def forward_headers(request: Request) -> dict[str, str]:
        allowed = {"authorization", "x-test-actor", "x-test-grants"}
        return {
            name: value
            for name, value in request.headers.items()
            if name.lower() in allowed
        }

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.get(
        "/api/v1/tooling/tools",
        response_model=ToolPage,
        operation_id="listTools",
        openapi_extra={"x-permission": "tool.read"},
    )
    def list_tools(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        category: Annotated[str | None, Query(max_length=64)] = None,
        status: Annotated[str | None, Query(max_length=32)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
    ) -> ToolPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.read"
        )
        return tooling.list_tools(context, category=category, status=status, query=query)

    @router.post(
        "/api/v1/tooling/tools",
        response_model=ToolDetailView,
        status_code=201,
        operation_id="registerTool",
        openapi_extra={"x-permission": "tool.write"},
    )
    def register_tool(
        body: ToolRegistrationInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ToolDetailView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.write"
        )
        view = tooling.register_tool(context, body, key, name_of(authenticated))
        etag(response, view.revision)
        return view

    @router.get(
        "/api/v1/tooling/tools/{tool_id}",
        response_model=ToolDetailView,
        operation_id="getTool",
        openapi_extra={"x-permission": "tool.read"},
    )
    def get_tool(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ToolDetailView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.read"
        )
        return tooling.tool_detail(context, tool_id)

    @router.patch(
        "/api/v1/tooling/tools/{tool_id}",
        response_model=ToolDetailView,
        operation_id="saveToolSchema",
        openapi_extra={"x-permission": "tool.write"},
    )
    def save_tool_schema(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        body: ToolSchemaInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ToolDetailView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.write"
        )
        view = tooling.save_tool_schema(
            context, tool_id, body, expected(if_match), key, name_of(authenticated)
        )
        etag(response, view.revision)
        return view

    @router.post(
        "/api/v1/tooling/tools/{tool_id}/policy",
        response_model=ToolDetailView,
        operation_id="saveToolPolicy",
        openapi_extra={"x-permission": "tool.write"},
    )
    def save_tool_policy(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        body: ToolPolicyInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ToolDetailView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.write"
        )
        view = tooling.save_tool_policy(
            context, tool_id, body, expected(if_match), key, name_of(authenticated)
        )
        etag(response, view.revision)
        return view

    @router.post(
        "/api/v1/tooling/tools/{tool_id}/verify",
        response_model=VerificationReport,
        operation_id="verifyTool",
        openapi_extra={"x-permission": "tool.verify"},
    )
    async def verify_tool(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> Any:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.verify"
        )
        return await tooling.verify_tool(
            context, tool_id, forward_headers(request), name_of(authenticated)
        )

    @router.get(
        "/api/v1/tooling/tools/{tool_id}/calls",
        response_model=list[CallView],
        operation_id="listToolCalls",
        openapi_extra={"x-permission": "tool.read"},
    )
    def list_tool_calls(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> list[CallView]:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.read"
        )
        return tooling.list_calls(context, tool_id, limit)

    @router.post(
        "/api/v1/tooling/tools/{tool_id}/calls",
        response_model=CallView,
        operation_id="callTool",
        openapi_extra={"x-permission": "tool.invoke"},
    )
    async def call_tool(
        tool_id: Annotated[str, Path(min_length=1, max_length=64)],
        body: ToolCallInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> Any:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.invoke"
        )
        return await tooling.call_tool(
            context,
            tool_id,
            body,
            forward_headers(request),
            actor_name=name_of(authenticated),
            authenticated=authenticated,
        )

    @router.get(
        "/api/v1/tooling/apis",
        response_model=ApiPage,
        operation_id="listApis",
        openapi_extra={"x-permission": "api.read"},
    )
    def list_apis(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        category: Annotated[str | None, Query(max_length=64)] = None,
        direction: Annotated[str | None, Query(max_length=32)] = None,
        status: Annotated[str | None, Query(max_length=32)] = None,
        project: Annotated[str | None, Query(max_length=200)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
    ) -> ApiPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.read"
        )
        return tooling.list_apis(
            context,
            category=category,
            direction=direction,
            status=status,
            project=project,
            query=query,
        )

    @router.post(
        "/api/v1/tooling/apis",
        response_model=ApiDetailView,
        status_code=201,
        operation_id="registerApi",
        openapi_extra={"x-permission": "api.write"},
    )
    def register_api(
        body: ApiRegistrationInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ApiDetailView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.write"
        )
        view = tooling.register_api(context, body, key, name_of(authenticated))
        etag(response, view.revision)
        return view

    @router.get(
        "/api/v1/tooling/apis/{api_id}",
        response_model=ApiDetailView,
        operation_id="getApi",
        openapi_extra={"x-permission": "api.read"},
    )
    def get_api(
        api_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ApiDetailView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.read"
        )
        return tooling.api_detail(context, api_id)

    @router.get(
        "/api/v1/tooling/apis/{api_id}/versions",
        response_model=list[ApiVersionView],
        operation_id="listApiVersions",
        openapi_extra={"x-permission": "api.read"},
    )
    def list_api_versions(
        api_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> list[ApiVersionView]:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.read"
        )
        return tooling.api_versions(context, api_id)

    @router.get(
        "/api/v1/tooling/apis/{api_id}/document",
        response_model=ApiDocumentView,
        operation_id="getApiDocument",
        openapi_extra={"x-permission": "api.read"},
    )
    def get_api_document(
        api_id: Annotated[str, Path(min_length=1, max_length=64)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        environment: Annotated[str, Query(max_length=32)] = "测试环境",
    ) -> ApiDocumentView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.read"
        )
        return tooling.api_document(context, api_id, environment)

    @router.post(
        "/api/v1/tooling/apis/{api_id}/contract-check",
        response_model=ContractCheckView,
        operation_id="checkApiContract",
        openapi_extra={"x-permission": "api.read"},
    )
    def check_api_contract(
        api_id: Annotated[str, Path(min_length=1, max_length=64)],
        body: ContractCheckInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ContractCheckView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "api.read"
        )
        return tooling.contract_check(context, api_id, body)

    @router.get(
        "/api/v1/tooling/mcp/services",
        response_model=list[McpServiceView],
        operation_id="listMcpServices",
        openapi_extra={"x-permission": "mcp.read"},
    )
    def list_mcp_services(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> list[McpServiceView]:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.read"
        )
        return gateway.list_services(context)

    @router.post(
        "/api/v1/tooling/mcp/services",
        response_model=McpServiceView,
        operation_id="saveMcpService",
        openapi_extra={"x-permission": "mcp.write"},
    )
    def save_mcp_service(
        body: McpServiceInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> McpServiceView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.write"
        )
        view = gateway.save_service(context, body, key, name_of(authenticated))
        etag(response, view.revision)
        return view

    @router.post(
        "/api/v1/tooling/mcp/services/{service_id}/discover",
        response_model=McpDiscoveryView,
        operation_id="discoverMcpCapabilities",
        openapi_extra={"x-permission": "mcp.write"},
    )
    async def discover_mcp(
        service_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> Any:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.write"
        )
        return await gateway.discover(context, service_id, forward_headers(request))

    @router.get(
        "/api/v1/tooling/mcp/services/{service_id}/capabilities",
        response_model=list[McpCapabilityView],
        operation_id="listMcpCapabilities",
        openapi_extra={"x-permission": "mcp.read"},
    )
    def list_mcp_capabilities(
        service_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> list[McpCapabilityView]:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.read"
        )
        return gateway.capabilities(context, service_id)

    @router.post(
        "/api/v1/tooling/mcp/services/{service_id}/resources/read",
        response_model=ResourceReadView,
        operation_id="readMcpResource",
        openapi_extra={"x-permission": "mcp.invoke"},
    )
    def read_mcp_resource(
        service_id: UUID,
        body: ResourceReadInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceReadView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.invoke"
        )
        return gateway.read_resource(context, service_id, body.uri)

    @router.post(
        "/api/v1/tooling/mcp/services/{service_id}/calls",
        response_model=McpCallView,
        operation_id="callMcpTool",
        openapi_extra={"x-permission": "mcp.invoke"},
    )
    async def call_mcp_tool(
        service_id: UUID,
        body: McpCallInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> Any:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.invoke"
        )
        return await gateway.call(
            context,
            service_id,
            body,
            forward_headers(request),
            name_of(authenticated),
        )

    @router.post(
        "/api/v1/mcp/store",
        operation_id="mcpStoreEndpoint",
        openapi_extra={"x-permission": "mcp.invoke"},
    )
    async def mcp_endpoint(
        body: JsonRpcMessage,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        protocol_version: Annotated[
            str | None, Header(alias="MCP-Protocol-Version")
        ] = None,
    ) -> Any:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "mcp.invoke"
        )
        version = protocol_version or "2026-07-28"
        if version not in PROTOCOL_VERSIONS:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": body.id,
                    "error": {
                        "code": -32022,
                        "message": "Unsupported protocol version",
                        "data": {
                            "supported": list(PROTOCOL_VERSIONS),
                            "requested": version,
                        },
                    },
                }
            )
        result = await gateway.handle(
            context,
            {
                "jsonrpc": body.jsonrpc,
                "id": body.id,
                "method": body.method,
                "params": body.params or {},
            },
            version,
            forward_headers(request),
        )
        if result is None:
            response.status_code = 202
            return Response(status_code=202)
        return JSONResponse(result)

    @router.get(
        "/api/v1/tooling/business/stores/{store_id}/metrics",
        operation_id="readStoreMetrics",
        openapi_extra={"x-permission": "tool.execute"},
        responses={
            404: {"description": "所选门店或日期没有可用指标记录"},
            422: {"description": "业务日期格式不正确"},
        },
    )
    def read_store_metrics(
        store_id: Annotated[str, Path(min_length=1, max_length=64)],
        report_date: Annotated[str, Query(min_length=10, max_length=10)],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> dict[str, Any]:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.execute"
        )
        return tooling.read_store_metrics(
            context, store_id, report_date, authenticated=authenticated
        )

    @router.post(
        "/api/v1/tooling/business/inventory/query",
        operation_id="queryStoreInventory",
        openapi_extra={"x-permission": "tool.execute"},
        responses={404: {"description": "所选门店或商品没有可用库存记录"}},
    )
    def query_store_inventory(
        body: InventoryQueryInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> dict[str, Any]:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.execute"
        )
        return tooling.query_inventory(context, body.store_id, body.product_id)

    @router.post(
        "/api/v1/tooling/business/replenishment-drafts",
        operation_id="createReplenishmentDraft",
        openapi_extra={"x-permission": "tool.execute"},
        responses={
            404: {"description": "当前门店没有匹配商品"},
            409: {"description": "单位、批次、来源快照或建议版本不一致"},
            422: {"description": "补货参数不完整或数量无效"},
        },
    )
    def create_replenishment_draft(
        body: dict[str, Any],
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> dict[str, Any]:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "tool.execute"
        )
        return tooling.create_draft(context, body, name_of(authenticated))

    application.include_router(router)
    return tooling
