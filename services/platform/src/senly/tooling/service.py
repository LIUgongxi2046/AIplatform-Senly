from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast
from urllib.parse import quote, urlencode
from uuid import UUID, uuid4

import httpx2 as httpx
from fastapi import FastAPI
from jsonschema.protocols import Validator as JsonSchemaValidator
from jsonschema.validators import validator_for
from referencing import Resource
from referencing.jsonschema import DRAFT202012, SchemaRegistry
from sqlalchemy import Connection, Engine, func, select, text

from senly.contracts.capability_models import ToolingResourceIdentity, ToolingResourceKind
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.tooling import store
from senly.tooling.access_grant_consumer import AccessGrantConsumer
from senly.tooling.models import (
    ApiDetailView,
    ApiDirection,
    ApiDocumentView,
    ApiEnvironmentView,
    ApiErrorContract,
    ApiMetrics,
    ApiPage,
    ApiRegistrationInput,
    ApiStage,
    ApiVersionView,
    ApiView,
    CallOutcome,
    CallView,
    ContractCheckInput,
    ContractCheckView,
    Decision,
    DocField,
    GrantStatus,
    GrantView,
    ToolCallInput,
    ToolDetailView,
    ToolFieldView,
    ToolMetrics,
    ToolMode,
    ToolPage,
    ToolPolicyInput,
    ToolPolicyView,
    ToolProtocol,
    ToolRegistrationInput,
    ToolSchemaInput,
    ToolStatus,
    ToolVersionView,
    ToolView,
    VerificationCaseView,
    VerificationConclusion,
    VerificationReport,
    VerificationState,
)

OPENAPI_PATH = "/openapi.json"
INTERNAL_MCP_PATH = "/api/v1/mcp/store"
INTERNAL_TOOLING_ORIGIN = "http://tooling.internal"
API_ENVIRONMENTS = ("开发环境", "测试环境", "生产环境")

STATUS_LABELS = {
    ToolStatus.DRAFT: "版本待验证",
    ToolStatus.VERIFIED: "需逐次确认",
    ToolStatus.ENABLED: "正常",
    ToolStatus.DISABLED: "异常待处置",
}
MODE_LABELS = {ToolMode.READ: "读取", ToolMode.WRITE: "写入"}
STAGE_LABELS = {
    ApiStage.DRAFT: "草稿",
    ApiStage.PENDING_VERIFICATION: "待核查",
    ApiStage.PUBLISHED: "已发布",
    ApiStage.RETAINED: "保留旧版",
}
DIRECTION_LABELS = {ApiDirection.PLATFORM: "平台提供", ApiDirection.ENTERPRISE: "企业接入"}
GRANT_LABELS = {
    GrantStatus.PENDING: "待审批",
    GrantStatus.GRANTED: "已授权",
    GrantStatus.REJECTED: "已拒绝",
    GrantStatus.REVOKED: "已收回",
    GrantStatus.EXPIRED: "已到期",
    GrantStatus.SUPERSEDED: "已替代",
}
OUTCOME_LABELS = {
    CallOutcome.SUCCEEDED: "调用完成",
    CallOutcome.FAILED: "调用失败",
    CallOutcome.REJECTED: "请求被拒绝",
    CallOutcome.WAITING: "等待本次确认",
    CallOutcome.UNKNOWN: "结果待核查",
}
VERIFICATION_CASES = 6


def _json_object(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return None


def _json_list(value: Any) -> list[Any] | None:
    if isinstance(value, list):
        return cast(list[Any], value)
    return None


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


class ApplicationTransport:
    """通过当前服务的真实路由执行工具调用，网络请求在数据库事务之外。"""

    def __init__(
        self,
        application: FastAPI,
        approved_external_read_urls: Sequence[str] = (),
        approved_external_mcp_urls: Sequence[str] = (),
    ) -> None:
        self.application = application
        self.approved_external_read_urls = self._approved_urls(approved_external_read_urls)
        self.approved_external_mcp_urls = self._approved_urls(approved_external_mcp_urls)

    @staticmethod
    def _approved_urls(raw_urls: Sequence[str]) -> frozenset[httpx.URL]:
        approved = []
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
    ) -> tuple[int, dict[str, Any]]:
        destination = self.require_destination(method, url, mcp=mcp)
        if destination.is_absolute_url:
            outbound_headers = {"Accept": "application/json"}
            if mcp:
                outbound_headers.update({
                    key: value for key, value in headers.items()
                    if key in {"MCP-Protocol-Version", "Mcp-Method", "Mcp-Name"}
                })
            async with httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(retries=0, trust_env=False),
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


def _time(value: Any) -> datetime:
    if isinstance(value, datetime):
        return store.utc(value)
    raise TypeError("记录缺少时点")


def _optional_time(value: Any) -> datetime | None:
    return None if value is None else _time(value)


def _policy_view(value: dict[str, Any], resource_scope: str, credential_ref: str) -> ToolPolicyView:
    return ToolPolicyView(
        write_mode=str(value.get("write_mode", "read_only")),
        resource_scope=str(value.get("resource_scope", resource_scope)),
        credential_ref=str(value.get("credential_ref", credential_ref)),
        approval_required=bool(value.get("approval_required", False)),
        idempotency_key_field=str(value.get("idempotency_key_field", "idempotency_key")),
        result_query=str(value.get("result_query", "按业务幂等键读取原调用记录")),
        postcondition=str(value.get("postcondition", "源系统返回业务编号与当前状态")),
        parameter_consistency=str(
            value.get("parameter_consistency", "来源版本 + 产物版本 + 参数指纹")
        ),
    )


class Tooling:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        openapi_provider: Callable[[], dict[str, Any]],
        transport: ApplicationTransport,
        mode: str,
        grant_consumer: AccessGrantConsumer | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.openapi_provider = openapi_provider
        self.transport = transport
        self.mode = mode
        self.grant_consumer = grant_consumer

    def scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise ToolingFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def write_audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
        outcome: Outcome,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise ToolingFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _tool_view(self, row: Any) -> ToolView:
        policy = dict(row["policy"])
        approval_required = bool(policy.get("approval_required", False))
        status = ToolStatus(row["status"])
        label = STATUS_LABELS[status]
        if status in {ToolStatus.ENABLED, ToolStatus.VERIFIED} and row["mode"] == ToolMode.WRITE:
            label = "审批约束" if approval_required else "需逐次确认"
        return ToolView(
            tool_id=row["tool_id"],
            resource_identity=ToolingResourceIdentity(
                environment_id=row["environment_id"],
                organization_id=row["organization_id"],
                resource_kind=ToolingResourceKind.TOOL,
                resource_id=row["resource_id"],
                resource_revision=str(row["revision"]),
            ),
            name=row["name"],
            category=row["category"],
            system=row["system_name"],
            protocol=ToolProtocol(row["protocol"]),
            operation=row["operation"],
            mode=ToolMode(row["mode"]),
            mode_label=MODE_LABELS[ToolMode(row["mode"])],
            version=row["tool_version"],
            status=status,
            status_label=label,
            scope=row["scope"],
            resource_scope=row["resource_scope"],
            credential_ref=row["credential_ref"],
            owner_name=row["owner_name"],
            revision=str(row["revision"]),
            updated_at=_time(row["updated_at"]),
            api_id=row["api_id"],
            mcp_service_id=(
                None if row["mcp_service_id"] is None else UUID(row["mcp_service_id"])
            ),
        )

    def _call_view(self, row: Any) -> CallView:
        outcome = CallOutcome(row["outcome"])
        request = row["request"]
        response = row["response"]
        return CallView(
            call_id=UUID(row["call_id"]),
            tool_id=row["tool_id"],
            kind=row["kind"],
            decision=Decision(row["decision"]),
            decision_reason=row["decision_reason"],
            outcome=outcome,
            outcome_label=OUTCOME_LABELS[outcome],
            http_status=row["http_status"],
            parameter_fingerprint=row["parameter_fingerprint"],
            source_version=row["source_version"],
            request_revision=row["request_revision"],
            idempotency_key=row["idempotency_key"],
            request=_json_object(request),
            response=_json_object(response),
            is_error=bool(row["is_error"]),
            reused=bool(row["reused"]),
            confirmation_ref=row["confirmation_ref"],
            created_at=_time(row["created_at"]),
            executed_at=_optional_time(row["executed_at"]),
            duration_ms=row["duration_ms"],
            actor_name=row["actor_name"],
        )

    def _tool_row(
        self, connection: Connection, context: TrustedExecutionContext, tool_id: str
    ) -> Any:
        row = (
            connection.execute(
                select(store.tool).where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.tool_id == tool_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ToolingFailure(404, "TOOL_UNAVAILABLE", "当前范围没有对应工具")
        return row

    def list_tools(
        self,
        context: TrustedExecutionContext,
        *,
        category: str | None,
        status: str | None,
        query: str | None,
    ) -> ToolPage:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            statement = select(store.tool).where(
                store.tool.c.environment_id == str(context.environment_id),
                store.tool.c.organization_id == str(context.organization_id),
            )
            if category and category != "全部":
                statement = statement.where(store.tool.c.category == category)
            rows = [
                row
                for row in connection.execute(statement.order_by(store.tool.c.tool_id)).mappings()
            ]
        items = [self._tool_view(row) for row in rows]
        if status and status != "全部":
            items = [item for item in items if item.status_label == status]
        if query:
            needle = query.strip().lower()
            if needle:
                items = [
                    item
                    for item in items
                    if needle
                    in " ".join(
                        [
                            item.tool_id,
                            item.name,
                            item.system,
                            item.protocol.value,
                            item.scope,
                            item.operation,
                        ]
                    ).lower()
                ]
        metrics = ToolMetrics(
            tools=len(items),
            controlled_actions=sum(1 for item in items if item.mode is ToolMode.WRITE),
            protocols=len({item.protocol for item in items}),
            boundary_cases=VERIFICATION_CASES,
        )
        return ToolPage(
            items=items,
            total=len(items),
            as_of=datetime.now(UTC),
            metrics=metrics,
        )

    def tool_detail(
        self, context: TrustedExecutionContext, tool_id: str
    ) -> ToolDetailView:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._tool_row(connection, context, tool_id)
            versions = [
                ToolVersionView(
                    version=item["tool_version"],
                    registered_at=_time(item["registered_at"]),
                    actor=item["actor"],
                    change_note=item["change_note"],
                    status=ToolStatus(item["status"]),
                )
                for item in connection.execute(
                    select(store.tool_version)
                    .where(
                        store.tool_version.c.environment_id == str(context.environment_id),
                        store.tool_version.c.organization_id == str(context.organization_id),
                        store.tool_version.c.tool_id == tool_id,
                    )
                    .order_by(store.tool_version.c.registered_at.desc())
                ).mappings()
            ]
            calls = [
                self._call_view(item)
                for item in connection.execute(
                    select(store.call_record)
                    .where(
                        store.call_record.c.environment_id == str(context.environment_id),
                        store.call_record.c.organization_id == str(context.organization_id),
                        store.call_record.c.tool_id == tool_id,
                    )
                    .order_by(store.call_record.c.created_at.desc())
                    .limit(8)
                ).mappings()
            ]
        summary = row["verification_summary"]
        report = (
            VerificationReport.model_validate(summary)
            if isinstance(summary, dict) and summary
            else None
        )
        policy_draft = (
            _policy_view(dict(row["policy_draft"]), row["resource_scope"], row["credential_ref"])
            if isinstance(row["policy_draft"], dict)
            else None
        )
        view = self._tool_view(row)
        tool_status = ToolStatus(row["status"])
        return ToolDetailView(
            **view.model_dump(),
            input_schema=dict(row["input_schema"]),
            output_schema=dict(row["output_schema"]),
            published_fields=schema_fields(dict(row["input_schema"])),
            policy=_policy_view(
                dict(row["policy"]), row["resource_scope"], row["credential_ref"]
            ),
            versions=versions,
            verification_state=VerificationState(row["verification_state"]),
            verification=report,
            calls=calls,
            draft_schema=(
                dict(row["draft_schema"]) if isinstance(row["draft_schema"], dict) else None
            ),
            draft_revision=(
                None if row["draft_saved_at"] is None else str(int(row["revision"]))
            ),
            draft_owner=row["draft_owner"],
            draft_saved_at=_optional_time(row["draft_saved_at"]),
            policy_draft=policy_draft,
            policy_draft_owner=row["policy_draft_owner"],
            policy_draft_at=_optional_time(row["policy_draft_at"]),
            can_edit=tool_status is not ToolStatus.DISABLED,
            can_invoke=tool_status is ToolStatus.ENABLED,
        )

    def save_tool_schema(
        self,
        context: TrustedExecutionContext,
        tool_id: str,
        body: ToolSchemaInput,
        expected_version: str | None,
        key: str,
        actor_name: str,
    ) -> ToolDetailView:
        if context.action != "tool.write":
            raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "当前请求超出授权动作")
        digest = parameter_digest(
            {
                "tool": tool_id,
                "schema": body.input_schema,
                "note": body.change_note,
                "version": expected_version,
            }
        )
        with self.engine.begin() as connection:
            self.scope(connection, context)
            replay = self.replay(connection, context, "tool.schema", key, digest)
            if replay is not None:
                return self.tool_detail(context, tool_id)
            row = self._tool_row(connection, context, tool_id)
            if expected_version is not None and expected_version != str(row["revision"]):
                raise ToolingFailure(412, "TOOL_VERSION_STALE", "工具定义已经变化，请重新读取")
            schema_validator(body.input_schema)
            revision = int(row["revision"]) + 1
            now = datetime.now(UTC)
            connection.execute(
                store.tool.update()
                .where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.tool_id == tool_id,
                )
                .values(
                    revision=revision,
                    draft_schema=body.input_schema,
                    draft_owner=actor_name,
                    draft_saved_at=now,
                    updated_at=now,
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="tool.schema.draft_saved",
                object_ref=f"tool:{tool_id}",
                object_version=revision,
                evidence=[f"tool-schema-revision:{revision}", f"tool:{tool_id}"],
                outcome=Outcome.Accepted,
            )
            response = {"tool_id": tool_id, "revision": str(revision)}
            self.remember(
                connection,
                context,
                operation="tool.schema",
                key=key,
                digest=digest,
                resource_id=tool_id,
                version=revision,
                response=response,
            )
        return self.tool_detail(context, tool_id)

    def save_tool_policy(
        self,
        context: TrustedExecutionContext,
        tool_id: str,
        body: ToolPolicyInput,
        expected_version: str | None,
        key: str,
        actor_name: str,
    ) -> ToolDetailView:
        if context.action != "tool.write":
            raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "当前请求超出授权动作")
        digest = parameter_digest(
            {
                "tool": tool_id,
                "policy": body.model_dump(),
                "version": expected_version,
            }
        )
        with self.engine.begin() as connection:
            self.scope(connection, context)
            replay = self.replay(connection, context, "tool.policy", key, digest)
            if replay is not None:
                return self.tool_detail(context, tool_id)
            row = self._tool_row(connection, context, tool_id)
            if expected_version is not None and expected_version != str(row["revision"]):
                raise ToolingFailure(412, "TOOL_VERSION_STALE", "工具策略已经变化，请重新读取")
            current = _policy_view(
                dict(row["policy"]), row["resource_scope"], row["credential_ref"]
            )
            if ToolMode(row["mode"]) is ToolMode.READ and body.write_mode != "read_only":
                raise ToolingFailure(409, "TOOL_READ_ONLY", "只读工具不能登记写入规则")
            draft = {
                "write_mode": body.write_mode,
                "resource_scope": body.resource_scope,
                "credential_ref": body.credential_ref,
                "approval_required": body.write_mode == "confirm_and_approval",
                "idempotency_key_field": current.idempotency_key_field,
                "result_query": current.result_query,
                "postcondition": current.postcondition,
                "parameter_consistency": current.parameter_consistency,
            }
            revision = int(row["revision"]) + 1
            now = datetime.now(UTC)
            connection.execute(
                store.tool.update()
                .where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.tool_id == tool_id,
                )
                .values(
                    revision=revision,
                    policy_draft=draft,
                    policy_draft_owner=actor_name,
                    policy_draft_at=now,
                    updated_at=now,
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="tool.policy.draft_saved",
                object_ref=f"tool:{tool_id}",
                object_version=revision,
                evidence=[f"tool-policy-revision:{revision}", f"tool:{tool_id}"],
                outcome=Outcome.Accepted,
            )
            self.remember(
                connection,
                context,
                operation="tool.policy",
                key=key,
                digest=digest,
                resource_id=tool_id,
                version=revision,
                response={"tool_id": tool_id, "revision": str(revision)},
            )
        return self.tool_detail(context, tool_id)

    def register_tool(
        self,
        context: TrustedExecutionContext,
        body: ToolRegistrationInput,
        key: str,
        actor_name: str,
    ) -> ToolDetailView:
        if context.action != "tool.write":
            raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "当前请求超出授权动作")
        schema_validator(body.input_schema)
        digest = parameter_digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.scope(connection, context)
            replay = self.replay(connection, context, "tool.register", key, digest)
            if replay is not None:
                return self.tool_detail(context, str(replay["tool_id"]))
            base = body.operation.lower().replace("/", "_").replace("{", "").replace("}", "")
            tool_id = "TOOL-" + "".join(
                character if character.isalnum() else "-" for character in base
            ).strip("-").upper()[:40]
            existing = connection.execute(
                select(store.tool.c.tool_id).where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.tool_id == tool_id,
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise ToolingFailure(409, "TOOL_ID_CONFLICT", "操作标识已登记其他工具")
            now = datetime.now(UTC)
            policy = {
                "write_mode": (
                    "confirm_and_approval" if body.mode is ToolMode.WRITE else "read_only"
                ),
                "resource_scope": body.resource_scope,
                "credential_ref": body.credential_ref,
                "approval_required": body.mode is ToolMode.WRITE,
                "idempotency_key_field": "idempotency_key",
                "result_query": "按业务幂等键读取原调用记录",
                "postcondition": "源系统返回业务编号与当前状态",
                "parameter_consistency": "来源版本 + 产物版本 + 参数指纹",
            }
            tool_version = "v0.1.0"
            connection.execute(
                store.tool.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    tool_id=tool_id,
                    revision=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    name=body.name,
                    category=body.category,
                    system_name=body.system,
                    protocol=body.protocol.value,
                    operation=body.operation,
                    mode=body.mode.value,
                    tool_version=tool_version,
                    status=ToolStatus.DRAFT.value,
                    scope=body.scope,
                    resource_scope=body.resource_scope,
                    credential_ref=body.credential_ref,
                    owner_name=actor_name,
                    api_id=body.api_id,
                    mcp_service_id=None,
                    endpoint=None,
                    input_schema=body.input_schema,
                    output_schema={"type": "object"},
                    policy=policy,
                    verification_state=VerificationState.NOT_RUN.value,
                )
            )
            connection.execute(
                store.tool_version.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    tool_id=tool_id,
                    tool_version=tool_version,
                    registered_at=now,
                    actor=actor_name,
                    change_note="登记工具定义",
                    status=ToolStatus.DRAFT.value,
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="tool.registered",
                object_ref=f"tool:{tool_id}",
                object_version=1,
                evidence=[f"tool:{tool_id}", "tool-version:" + tool_version],
                outcome=Outcome.Accepted,
            )
            self.remember(
                connection,
                context,
                operation="tool.register",
                key=key,
                digest=digest,
                resource_id=tool_id,
                version=1,
                response={"tool_id": tool_id},
            )
        return self.tool_detail(context, tool_id)

    def list_calls(
        self, context: TrustedExecutionContext, tool_id: str, limit: int
    ) -> list[CallView]:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            self._tool_row(connection, context, tool_id)
            rows = connection.execute(
                select(store.call_record)
                .where(
                    store.call_record.c.environment_id == str(context.environment_id),
                    store.call_record.c.organization_id == str(context.organization_id),
                    store.call_record.c.tool_id == tool_id,
                )
                .order_by(store.call_record.c.created_at.desc())
                .limit(limit)
            ).mappings()
            return [self._call_view(row) for row in rows]

    def authorized_stores(
        self, connection: Connection, context: TrustedExecutionContext
    ) -> set[str]:
        scope = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        inventory = connection.execute(
            select(store.inventory_snapshot.c.store_id)
            .where(
                store.inventory_snapshot.c.environment_id == scope["environment"],
                store.inventory_snapshot.c.organization_id == scope["organization"],
            )
            .distinct()
        ).scalars()
        metrics = connection.execute(
            select(store.store_metric.c.store_id)
            .where(
                store.store_metric.c.environment_id == scope["environment"],
                store.store_metric.c.organization_id == scope["organization"],
            )
            .distinct()
        ).scalars()
        return set(inventory) | set(metrics)

    def confirmation_ref(self, fingerprint: str) -> str:
        return "CFM-" + fingerprint[:16].upper()

    def _preflight(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: Any,
        body: ToolCallInput,
    ) -> tuple[Decision, str, str]:
        """返回 CP03 判定、原因与参数指纹。"""
        fingerprint = parameter_digest(body.arguments)
        if ToolStatus(row["status"]) is not ToolStatus.ENABLED:
            return Decision.DENY, "工具当前不可调用，停用状态阻止新请求", fingerprint
        validator = schema_validator(dict(row["input_schema"]))
        errors = sorted(validator.iter_errors(body.arguments), key=lambda item: list(item.path))
        if errors:
            detail = "；".join(
                "/".join(str(part) for part in error.path) + " " + error.message
                for error in errors[:5]
            )
            return Decision.DENY, "参数不符合当前工具定义：" + detail, fingerprint
        policy = dict(row["policy"])
        if isinstance(body.arguments.get("store_id"), str):
            stores = self.authorized_stores(connection, context)
            if body.arguments["store_id"] not in stores:
                return Decision.DENY, "当前组织范围没有该门店的数据授权", fingerprint
        if ToolMode(row["mode"]) is ToolMode.READ:
            return Decision.ALLOW, "只读工具在当前资源范围内允许调用", fingerprint
        expected_source = body.arguments.get("source_snapshot")
        expected_revision = body.arguments.get("request_revision")
        if body.source_version is not None and body.source_version != expected_source:
            return Decision.DENY, "来源快照与本次参数不一致，请重新取数", fingerprint
        if (
            body.request_revision is not None
            and expected_revision is not None
            and body.request_revision != expected_revision
        ):
            return Decision.DENY, "请求版本与本次参数不一致，请重新核对建议", fingerprint
        if policy.get("approval_required") and body.approval_ref is None:
            return (
                Decision.ASK,
                "写入工具需要本次确认；确认后按参数指纹绑定本次请求",
                fingerprint,
            )
        expected_ref = self.confirmation_ref(fingerprint)
        if body.approval_ref != expected_ref:
            return Decision.DENY, "确认引用与当前参数或版本不一致", fingerprint
        return Decision.ALLOW, "本次确认与参数版本一致，允许执行写入", fingerprint

    def _record_call(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        call_id: UUID,
        tool_id: str,
        kind: str,
        decision: Decision,
        reason: str,
        outcome: CallOutcome,
        http_status: int | None,
        fingerprint: str,
        body: ToolCallInput,
        request: dict[str, Any] | None,
        response: dict[str, Any] | None,
        is_error: bool,
        reused: bool,
        confirmation_ref: str | None,
        actor_name: str,
        created_at: datetime,
        executed_at: datetime | None,
        duration_ms: int | None,
        verification_case: str | None,
    ) -> None:
        connection.execute(
            store.call_record.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                call_id=str(call_id),
                tool_id=tool_id,
                kind=kind,
                decision=decision.value,
                decision_reason=reason,
                outcome=outcome.value,
                http_status=http_status,
                parameter_fingerprint=fingerprint,
                source_version=body.source_version,
                request_revision=body.request_revision,
                idempotency_key=body.idempotency_key,
                request=request,
                response=response,
                is_error=is_error,
                reused=reused,
                confirmation_ref=confirmation_ref,
                verification_case=verification_case,
                actor_id=str(context.executor_id),
                actor_name=actor_name,
                created_at=created_at,
                executed_at=executed_at,
                duration_ms=duration_ms,
            )
        )

    async def call_tool(
        self,
        context: TrustedExecutionContext,
        tool_id: str,
        body: ToolCallInput,
        headers: dict[str, str],
        *,
        kind: str = "REST",
        actor_name: str,
        authenticated: AuthenticatedIdentity | None = None,
    ) -> CallView:
        if context.action not in {"tool.invoke", "tool.verify", "mcp.invoke"}:
            raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "当前请求超出授权动作")
        command_key = parameter_digest({"tool_id": tool_id, "key": body.idempotency_key})
        command_digest = parameter_digest({
            "input": body.model_dump(mode="json"),
            "kind": kind,
            "action": context.action,
            "purpose": context.purpose,
            "initiator_id": str(context.initiator_id),
        })
        with self.engine.begin() as connection:
            self.scope(connection, context)
            lock_key = (
                f"tooling:callTool:{context.environment_id}:"
                f"{context.organization_id}:{command_key}"
            )
            connection.execute(
                select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0)))
            )
            row = self._tool_row(connection, context, tool_id)
            grant_access = None
            if (
                self.grant_consumer is not None
                and context.action == "tool.invoke"
                and ToolMode(row["mode"]) is ToolMode.READ
                and row["api_id"] is not None
            ):
                if authenticated is None:
                    raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "缺少当前工具调用身份")
                api = self._api_row(connection, context, row["api_id"])
                grant_access = self.grant_consumer.authorize_api_read(
                    connection, authenticated, context, api["resource_id"], api["revision"]
                )
            existing = (
                connection.execute(
                    select(store.call_record).where(
                        store.call_record.c.environment_id == str(context.environment_id),
                        store.call_record.c.organization_id == str(context.organization_id),
                        store.call_record.c.tool_id == tool_id,
                        store.call_record.c.idempotency_key == body.idempotency_key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if existing["actor_id"] != str(context.executor_id):
                    raise ToolingFailure(403, "TOOL_CALL_SCOPE_DENIED", "原工具调用属于其他主体")
                command = connection.execute(
                    select(store.command.c.parameter_hash, store.command.c.resource_id).where(
                        store.command.c.environment_id == str(context.environment_id),
                        store.command.c.organization_id == str(context.organization_id),
                        store.command.c.operation == "callTool",
                        store.command.c.idempotency_key == command_key,
                    )
                ).one_or_none()
                if command is not None and command.resource_id != existing["call_id"]:
                    raise ValueError("工具命令和原调用编号不一致")
                if (
                    (command is not None and command.parameter_hash != command_digest)
                    or existing["parameter_fingerprint"] != parameter_digest(body.arguments)
                    or existing["source_version"] != body.source_version
                    or existing["request_revision"] != body.request_revision
                    or existing["verification_case"] != body.verification_case
                    or existing["kind"] != kind
                ):
                    raise ToolingFailure(
                        409, "IDEMPOTENCY_CONFLICT", "同一幂等键对应的业务参数已经变化"
                    )
                view = self._call_view(existing)
                return view.model_copy(update={"reused": True})
            decision, reason, fingerprint = self._preflight(connection, context, row, body)
            now = datetime.now(UTC)
            call_id = store.new_id()
            self.remember(
                connection,
                context,
                operation="callTool",
                key=command_key,
                digest=command_digest,
                resource_id=str(call_id),
                version=1,
                response={"call_id": str(call_id)},
            )
            confirmation_ref = (
                self.confirmation_ref(fingerprint) if decision is Decision.ASK else None
            )
            if decision is not Decision.ALLOW:
                response = {
                    "error": {
                        "code": (
                            "CONFIRMATION_REQUIRED"
                            if decision is Decision.ASK
                            else "CALL_REJECTED"
                        ),
                        "message": reason,
                        "parameter_fingerprint": fingerprint,
                    }
                }
                outcome = (
                    CallOutcome.WAITING if decision is Decision.ASK else CallOutcome.REJECTED
                )
                self._record_call(
                    connection,
                    context,
                    call_id=call_id,
                    tool_id=tool_id,
                    kind=kind,
                    decision=decision,
                    reason=reason,
                    outcome=outcome,
                    http_status=None,
                    fingerprint=fingerprint,
                    body=body,
                    request=body.arguments,
                    response=response,
                    is_error=True,
                    reused=False,
                    confirmation_ref=confirmation_ref,
                    actor_name=actor_name,
                    created_at=now,
                    executed_at=None,
                    duration_ms=None,
                    verification_case=body.verification_case,
                )
                self.write_audit(
                    connection,
                    context,
                    resource_id=call_id,
                    event_type=(
                        "tool.call.waiting"
                        if decision is Decision.ASK
                        else "tool.call.rejected"
                    ),
                    object_ref=f"tool-call:{call_id}",
                    object_version=1,
                    evidence=[f"tool:{tool_id}", f"parameter:{fingerprint}"],
                    outcome=(
                        Outcome.Accepted if decision is Decision.ASK else Outcome.Rejected
                    ),
                )
                return self._call_view(
                    connection.execute(
                        select(store.call_record).where(
                            store.call_record.c.call_id == str(call_id)
                        )
                    )
                    .mappings()
                    .one()
                )
            if row["api_id"] is None:
                raise ToolingFailure(409, "TOOL_API_UNBOUND", "当前工具没有登记可执行接口")
            api = self._api_row(connection, context, row["api_id"])
            method = api["method"]
            path = api["path"]
            arguments = dict(body.arguments)
            url = _fill_path(path, arguments)
            json_body = None
            if method == "GET":
                path_names = set(_path_names(path))
                query = {name: value for name, value in arguments.items() if name not in path_names}
                if query:
                    url += "?" + urlencode(query)
            else:
                json_body = arguments
            self.transport.require_destination(method, url)
            request_payload = {
                "tool_id": tool_id,
                "operation": row["operation"],
                "arguments": body.arguments,
                "source_version": body.source_version,
                "request_revision": body.request_revision,
                "parameter_fingerprint": fingerprint,
            }
            if grant_access is not None:
                request_payload["access_grant"] = grant_access.references()
            self._record_call(
                connection,
                context,
                call_id=call_id,
                tool_id=tool_id,
                kind=kind,
                decision=decision,
                reason=reason,
                outcome=CallOutcome.WAITING,
                http_status=None,
                fingerprint=fingerprint,
                body=body,
                request=request_payload,
                response=None,
                is_error=False,
                reused=False,
                confirmation_ref=None,
                actor_name=actor_name,
                created_at=now,
                executed_at=None,
                duration_ms=None,
                verification_case=body.verification_case,
            )
        started = datetime.now(UTC)
        status: int | None = None
        response_payload: dict[str, Any]
        outcome: CallOutcome
        try:
            status, response_payload = await self.transport.request(
                method,
                url,
                headers,
                json_body,
            )
            if 200 <= status < 300:
                outcome = CallOutcome.SUCCEEDED
            elif 400 <= status < 500:
                outcome = CallOutcome.REJECTED
            else:
                outcome = CallOutcome.FAILED
        except TransportTimeout:
            status = None
            response_payload = {
                "error": {"code": "UPSTREAM_TIMEOUT", "message": "上游请求超时，结果待核查"}
            }
            outcome = (
                CallOutcome.FAILED
                if ToolMode(row["mode"]) is ToolMode.READ
                else CallOutcome.UNKNOWN
            )
        except TransportUnavailable:
            status = None
            response_payload = {
                "error": {"code": "UPSTREAM_UNAVAILABLE", "message": "上游请求无法建立"}
            }
            outcome = (
                CallOutcome.FAILED
                if ToolMode(row["mode"]) is ToolMode.READ
                else CallOutcome.UNKNOWN
            )
        finished = datetime.now(UTC)
        duration = int((finished - started).total_seconds() * 1000)
        is_error = outcome is not CallOutcome.SUCCEEDED
        with self.engine.begin() as connection:
            self.scope(connection, context)
            connection.execute(
                store.call_record.update()
                .where(store.call_record.c.call_id == str(call_id))
                .values(
                    outcome=outcome.value,
                    http_status=status,
                    response=response_payload,
                    is_error=is_error,
                    executed_at=finished,
                    duration_ms=duration,
                )
            )
            audit_outcome = {
                CallOutcome.SUCCEEDED: Outcome.Succeeded,
                CallOutcome.FAILED: Outcome.Failed,
                CallOutcome.REJECTED: Outcome.Rejected,
                CallOutcome.UNKNOWN: Outcome.Unknown,
            }[outcome]
            self.write_audit(
                connection,
                context,
                resource_id=call_id,
                event_type="tool.call." + outcome.value.lower(),
                object_ref=f"tool-call:{call_id}",
                object_version=1,
                evidence=[
                    f"tool:{tool_id}",
                    f"parameter:{fingerprint}",
                    f"http:{status}",
                ],
                outcome=audit_outcome,
            )
            return self._call_view(
                connection.execute(
                    select(store.call_record).where(
                        store.call_record.c.call_id == str(call_id)
                    )
                )
                .mappings()
                .one()
            )

    def _api_for_tool(
        self, context: TrustedExecutionContext, tool_id: str
    ) -> dict[str, Any]:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            tool_row = self._tool_row(connection, context, tool_id)
            api_id = tool_row["api_id"]
            if api_id is None:
                raise ToolingFailure(409, "TOOL_API_UNBOUND", "当前工具没有登记可执行接口")
            api_row = (
                connection.execute(
                    select(store.api_registry).where(
                        store.api_registry.c.environment_id == str(context.environment_id),
                        store.api_registry.c.organization_id == str(context.organization_id),
                        store.api_registry.c.api_id == api_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if api_row is None:
                raise ToolingFailure(409, "TOOL_API_UNAVAILABLE", "工具绑定的接口不存在")
            return dict(api_row)

    async def verify_tool(
        self,
        context: TrustedExecutionContext,
        tool_id: str,
        headers: dict[str, str],
        actor_name: str,
    ) -> VerificationReport:
        if context.action != "tool.verify":
            raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "当前请求超出授权动作")
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._tool_row(connection, context, tool_id)
            stores = sorted(self.authorized_stores(connection, context))
            sample_store = (
                connection.execute(
                    select(store.store_metric)
                    .where(
                        store.store_metric.c.environment_id == str(context.environment_id),
                        store.store_metric.c.organization_id == str(context.organization_id),
                    )
                    .order_by(store.store_metric.c.business_date.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            inventory = (
                connection.execute(
                    select(store.inventory_snapshot)
                    .where(
                        store.inventory_snapshot.c.environment_id == str(context.environment_id),
                        store.inventory_snapshot.c.organization_id == str(context.organization_id),
                    )
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            tool_id_value = row["tool_id"]
            tool_version = row["tool_version"]
            mode = ToolMode(row["mode"])
            api_id_value = row["api_id"]
        if mode is ToolMode.READ and api_id_value is not None:
            api_row = self._api_for_tool(context, tool_id_value)
            if api_row["path"].startswith(("http://", "https://")):
                executed_at = datetime.now(UTC)
                probe_status: int | None = None
                probe_payload: dict[str, Any] | None = None
                passed = False
                check_msg = ""
                try:
                    probe_status, probe_payload = await self.transport.request(
                        api_row["method"], api_row["path"], {}, None
                    )
                    passed = 200 <= probe_status < 300
                    check_msg = (
                        f"HTTP {probe_status} 响应正常，已启用只读工具"
                        if passed
                        else f"HTTP {probe_status} 响应异常"
                    )
                except (TransportTimeout, TransportUnavailable) as error:
                    check_msg = str(error)
                cases = [
                    VerificationCaseView(
                        case_code="CASE-HTTP-001",
                        scenario="只读 HTTP 工具连通验证",
                        parameters={},
                        http_status=probe_status,
                        response=probe_payload,
                        check_result=check_msg,
                        conclusion=(
                            VerificationConclusion.PASSED
                            if passed
                            else VerificationConclusion.FAILED
                        ),
                        call_id=None,
                        executed_at=executed_at,
                    )
                ]
                if passed:
                    with self.engine.begin() as connection:
                        self.scope(connection, context)
                        connection.execute(
                            store.tool.update()
                            .where(
                                store.tool.c.environment_id == str(context.environment_id),
                                store.tool.c.organization_id == str(context.organization_id),
                                store.tool.c.tool_id == tool_id_value,
                            )
                            .values(
                                status=ToolStatus.ENABLED.value,
                                updated_at=executed_at,
                            )
                        )
                return self._store_verification(
                    context, tool_id_value, tool_version, cases, executed_at
                )
        base_arguments = self._sample_arguments(
            dict(row["input_schema"]), sample_store, inventory
        )
        cases: list[VerificationCaseView] = []
        run_prefix = "VERIFY-" + tool_id_value + "-" + datetime.now(UTC).strftime("%Y%m%d")
        if base_arguments is None or not stores:
            executed_at = datetime.now(UTC)
            cases.append(
                VerificationCaseView(
                    case_code="CASE-000",
                    scenario="准备验证业务对象",
                    parameters={},
                    http_status=None,
                    response=None,
                    check_result="当前环境没有可用于验证的门店、指标或库存记录",
                    conclusion=VerificationConclusion.NOT_EXECUTED,
                    call_id=None,
                    executed_at=executed_at,
                )
            )
            report = self._store_verification(
                context, tool_id_value, tool_version, cases, executed_at
            )
            return report
        first_body = ToolCallInput(
            arguments={**base_arguments, "idempotency_key": run_prefix + "-ALLOW"},
            source_version=base_arguments.get("source_snapshot"),
            request_revision=base_arguments.get("request_revision"),
            idempotency_key=run_prefix + "-ALLOW",
            verification_case="CASE-001",
        )
        fingerprint = parameter_digest(first_body.arguments)
        if mode is ToolMode.WRITE:
            first_body = first_body.model_copy(
                update={
                    "approval_ref": self.confirmation_ref(fingerprint),
                    "confirmation": True,
                }
            )
        first = await self.call_tool(
            context,
            tool_id_value,
            first_body,
            headers,
            actor_name=actor_name,
        )
        cases.append(
            self._verification_case(
                "CASE-001",
                "授权范围内请求",
                base_arguments,
                first,
                first.decision is Decision.ALLOW and first.outcome is CallOutcome.SUCCEEDED,
            )
        )
        missing = dict(base_arguments)
        schema = cast(dict[str, Any], dict(row["input_schema"]))
        required = _json_list(schema.get("required"))
        required_name: str | None = required[0] if required else None
        if required_name is None:
            properties = _json_object(schema.get("properties"))
            required_name = (
                next(iter(properties), None) if properties is not None else None
            )
        if required_name is not None:
            missing.pop(required_name, None)
        missing_body = ToolCallInput(
            arguments={**missing, "idempotency_key": run_prefix + "-MISSING"},
            idempotency_key=run_prefix + "-MISSING",
            verification_case="CASE-002",
        )
        second = await self.call_tool(
            context,
            tool_id_value,
            missing_body,
            headers,
            actor_name=actor_name,
        )
        cases.append(
            self._verification_case(
                "CASE-002",
                "缺少必填参数",
                missing,
                second,
                second.decision is Decision.DENY
                and second.outcome is CallOutcome.REJECTED,
            )
        )
        scope_arguments = dict(base_arguments)
        scope_arguments["store_id"] = "STORE-UNAUTHORIZED"
        scope_arguments["idempotency_key"] = run_prefix + "-SCOPE"
        third = await self.call_tool(
            context,
            tool_id_value,
            ToolCallInput(
                arguments=scope_arguments,
                idempotency_key=run_prefix + "-SCOPE",
                verification_case="CASE-003",
            ),
            headers,
            actor_name=actor_name,
        )
        cases.append(
            self._verification_case(
                "CASE-003",
                "越权门店范围",
                scope_arguments,
                third,
                third.decision is Decision.DENY,
            )
        )
        if mode is ToolMode.WRITE:
            version_arguments = dict(base_arguments)
            version_arguments["source_snapshot"] = "STALE-SNAPSHOT"
            version_arguments["idempotency_key"] = run_prefix + "-VERSION"
            fourth = await self.call_tool(
                context,
                tool_id_value,
                ToolCallInput(
                    arguments=version_arguments,
                    source_version="STALE-SNAPSHOT",
                    request_revision=base_arguments.get("request_revision"),
                    idempotency_key=run_prefix + "-VERSION",
                    verification_case="CASE-004",
                ),
                headers,
                actor_name=actor_name,
            )
            cases.append(
                self._verification_case(
                    "CASE-004",
                    "来源快照已变化",
                    version_arguments,
                    fourth,
                    "STALE" in fourth.decision_reason
                    or fourth.decision is Decision.DENY,
                )
            )
        else:
            cases.append(
                VerificationCaseView(
                    case_code="CASE-004",
                    scenario="来源版本改变",
                    parameters={},
                    http_status=None,
                    response=None,
                    check_result="只读工具不绑定写入来源版本，按重复请求与资源范围核查",
                    conclusion=VerificationConclusion.NOT_EXECUTED,
                    call_id=None,
                    executed_at=datetime.now(UTC),
                )
            )
        duplicate = await self.call_tool(
            context,
            tool_id_value,
            first_body.model_copy(update={"verification_case": "CASE-005"}),
            headers,
            actor_name=actor_name,
        )
        cases.append(
            self._verification_case(
                "CASE-005",
                "重复请求返回原记录",
                base_arguments,
                duplicate,
                duplicate.reused and duplicate.call_id == first.call_id,
            )
        )
        cases.append(
            VerificationCaseView(
                case_code="CASE-006",
                scenario="上游异常与未知结果",
                parameters={},
                http_status=None,
                response=None,
                check_result="当前环境未登记可控的上游异常端点；调用链路按超时记录结果待核查，不自动重试",
                conclusion=VerificationConclusion.NOT_EXECUTED,
                call_id=None,
                executed_at=datetime.now(UTC),
            )
        )
        executed_at = datetime.now(UTC)
        return self._store_verification(
            context, tool_id_value, tool_version, cases, executed_at
        )

    def _verification_case(
        self,
        code: str,
        scenario: str,
        parameters: dict[str, Any],
        call: CallView,
        passed: bool,
    ) -> VerificationCaseView:
        return VerificationCaseView(
            case_code=code,
            scenario=scenario,
            parameters=parameters,
            http_status=call.http_status,
            response=call.response,
            check_result=(
                f"{call.decision.value} · {call.outcome_label} · {call.decision_reason}"
            ),
            conclusion=(
                VerificationConclusion.PASSED if passed else VerificationConclusion.FAILED
            ),
            call_id=call.call_id,
            executed_at=call.created_at,
        )

    def _store_verification(
        self,
        context: TrustedExecutionContext,
        tool_id: str,
        tool_version: str,
        cases: list[VerificationCaseView],
        executed_at: datetime,
    ) -> VerificationReport:
        passed = sum(
            1 for item in cases if item.conclusion is VerificationConclusion.PASSED
        )
        failed = sum(
            1 for item in cases if item.conclusion is VerificationConclusion.FAILED
        )
        pending = sum(
            1
            for item in cases
            if item.conclusion in {
                VerificationConclusion.PENDING,
                VerificationConclusion.NOT_EXECUTED,
            }
        )
        conclusion = (
            "全部验证用例通过"
            if failed == 0 and pending == 0
            else "存在未通过的验证用例"
            if failed > 0
            else "存在待执行的验证用例"
        )
        report = VerificationReport(
            tool_id=tool_id,
            tool_version=tool_version,
            executed_at=executed_at,
            cases=cases,
            passed=passed,
            failed=failed,
            pending=pending,
            conclusion=conclusion,
        )
        state = (
            VerificationState.PASSED
            if failed == 0 and pending == 0
            else VerificationState.FAILED
            if failed > 0
            else VerificationState.NOT_RUN
        )
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._tool_row(connection, context, tool_id)
            for item in cases:
                connection.execute(
                    store.verification_run.insert().values(
                        environment_id=str(context.environment_id),
                        organization_id=str(context.organization_id),
                        run_id=str(store.new_id()),
                        tool_id=tool_id,
                        tool_version=tool_version,
                        case_code=item.case_code,
                        scenario=item.scenario,
                        parameters=item.parameters,
                        http_status=item.http_status,
                        response=item.response,
                        check_result=item.check_result,
                        conclusion=item.conclusion.value,
                        call_id=None if item.call_id is None else str(item.call_id),
                        executed_at=item.executed_at,
                    )
                )
            connection.execute(
                store.tool.update()
                .where(
                    store.tool.c.environment_id == str(context.environment_id),
                    store.tool.c.organization_id == str(context.organization_id),
                    store.tool.c.tool_id == tool_id,
                )
                .values(
                    verification_state=state.value,
                    verification_summary=report.model_dump(mode="json"),
                    updated_at=datetime.now(UTC),
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="tool.verification.recorded",
                object_ref=f"tool:{tool_id}",
                object_version=int(row["revision"]),
                evidence=[
                    f"tool:{tool_id}",
                    f"verification-passed:{passed}",
                    f"verification-failed:{failed}",
                ],
                outcome=Outcome.Succeeded if failed == 0 else Outcome.Failed,
            )
        return report

    def _sample_arguments(
        self,
        schema: dict[str, Any],
        metric: Any,
        inventory: Any,
    ) -> dict[str, Any] | None:
        if inventory is None and metric is None:
            return None
        arguments: dict[str, Any] = {}
        if inventory is not None:
            arguments.update(
                {
                    "store_id": inventory["store_id"],
                    "product_id": inventory["product_id"],
                    "unit": inventory["unit"],
                    "batch": inventory["batch"],
                    "quantity": max(
                        1,
                        int(inventory["safety_stock"]) - int(inventory["available"]),
                    ),
                    "source_snapshot": inventory["source_snapshot"],
                    "request_revision": int(inventory["request_revision"]),
                }
            )
        if metric is not None:
            arguments["store_id"] = metric["store_id"]
            arguments["report_date"] = metric["business_date"].isoformat()
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            return arguments
        selected = {key: value for key, value in arguments.items() if key in properties}
        return selected or None

    def list_apis(
        self,
        context: TrustedExecutionContext,
        *,
        category: str | None,
        direction: str | None,
        status: str | None,
        project: str | None,
        query: str | None,
    ) -> ApiPage:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            rows = [
                dict(row)
                for row in connection.execute(
                    select(store.api_registry)
                    .where(
                        store.api_registry.c.environment_id == str(context.environment_id),
                        store.api_registry.c.organization_id == str(context.organization_id),
                    )
                    .order_by(store.api_registry.c.api_id)
                ).mappings()
            ]
        items = [self._api_view(row) for row in rows]
        if category and category != "全部":
            items = [item for item in items if item.category == category]
        if direction and direction != "全部":
            items = [item for item in items if item.direction_label == direction]
        if status and status != "全部":
            if status == "草稿与待核查":
                items = [
                    item
                    for item in items
                    if item.stage in {ApiStage.DRAFT, ApiStage.PENDING_VERIFICATION}
                ]
            elif status == "已发布":
                items = [item for item in items if item.stage is ApiStage.PUBLISHED]
            else:
                items = [item for item in items if item.stage_label == status]
        if project and project not in {"全部", "全部项目"}:
            items = [item for item in items if item.project_name == project]
        if query:
            needle = query.strip().lower()
            if needle:
                items = [
                    item
                    for item in items
                    if needle
                    in " ".join(
                        [
                            item.api_id,
                            item.name,
                            item.system,
                            item.path,
                            item.category,
                            item.owner_name,
                        ]
                    ).lower()
                ]
        metrics = ApiMetrics(
            total=len(rows),
            platform=sum(1 for item in rows if _direction(item) is ApiDirection.PLATFORM),
            enterprise=sum(1 for item in rows if _direction(item) is ApiDirection.ENTERPRISE),
            attention=sum(
                1
                for item in rows
                if item["stage"] in {ApiStage.DRAFT.value, ApiStage.PENDING_VERIFICATION.value}
            ),
        )
        return ApiPage(
            items=items,
            total=len(items),
            as_of=datetime.now(UTC),
            metrics=metrics,
        )

    def _api_view(self, row: Any) -> ApiView:
        stage = ApiStage(row["stage"])
        direction = ApiDirection(row["direction"])
        return ApiView(
            api_id=row["api_id"],
            resource_identity=ToolingResourceIdentity(
                environment_id=row["environment_id"],
                organization_id=row["organization_id"],
                resource_kind=ToolingResourceKind.API,
                resource_id=row["resource_id"],
                resource_revision=str(row["revision"]),
            ),
            name=row["name"],
            category=row["category"],
            direction=direction,
            direction_label=DIRECTION_LABELS[direction],
            project_name=row["project_name"],
            system=row["system_name"],
            method=row["method"],
            path=row["path"],
            operation_id=row["operation_id"],
            version=row["api_version"],
            stage=stage,
            stage_label=STAGE_LABELS[stage],
            owner_name=row["owner_name"],
            scope=row["scope"],
            description=row["description"],
            environment=row["api_environment"],
            revision=str(row["revision"]),
            updated_at=_time(row["updated_at"]),
        )

    def _api_row(
        self, connection: Connection, context: TrustedExecutionContext, api_id: str
    ) -> Any:
        row = (
            connection.execute(
                select(store.api_registry).where(
                    store.api_registry.c.environment_id == str(context.environment_id),
                    store.api_registry.c.organization_id == str(context.organization_id),
                    store.api_registry.c.api_id == api_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ToolingFailure(404, "API_UNAVAILABLE", "当前范围没有对应接口")
        return row

    def api_detail(
        self, context: TrustedExecutionContext, api_id: str
    ) -> ApiDetailView:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._api_row(connection, context, api_id)
            grant_rows = connection.execute(
                select(store.access_grant)
                .where(
                    store.access_grant.c.environment_id == str(context.environment_id),
                    store.access_grant.c.organization_id == str(context.organization_id),
                    store.access_grant.c.api_id == api_id,
                )
                .order_by(store.access_grant.c.created_at.desc())
            ).mappings()
            grants = [
                GrantView(
                    grant_id=UUID(item["grant_id"]),
                    api_id=item["api_id"],
                    project_name=item["project_name"],
                    consumer=item["consumer"],
                    environment=item["grant_environment"],
                    scope=item["scope"],
                    rpm=int(item["rpm"]),
                    daily_budget=str(item["daily_budget"]),
                    expires_at=item["expires_at"],
                    status=GrantStatus(item["status"]),
                    status_label=GRANT_LABELS[GrantStatus(item["status"])],
                    applicant=item["applicant"],
                    reviewer=item["reviewer"],
                    credential_ref=item["credential_ref"],
                    reason=item["reason"],
                )
                for item in grant_rows
            ]
        view = self._api_view(row)
        environment = row["api_environment"]
        document = self.openapi_provider()
        server = ""
        servers = _json_list(document.get("servers"))
        if servers:
            first = _json_object(servers[0])
            if first is not None:
                server = str(first.get("url", ""))
        environments = [
            ApiEnvironmentView(
                environment=environment,
                version=row["api_version"],
                scope=row["scope"],
                endpoint=server + row["path"],
            )
        ]
        return ApiDetailView(
            **view.model_dump(),
            environments=environments,
            grants=grants,
            errors=_error_contracts(document, row["path"], row["method"]),
        )

    def api_versions(
        self, context: TrustedExecutionContext, api_id: str
    ) -> list[ApiVersionView]:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            self._api_row(connection, context, api_id)
            rows = connection.execute(
                select(store.api_version)
                .where(
                    store.api_version.c.environment_id == str(context.environment_id),
                    store.api_version.c.organization_id == str(context.organization_id),
                    store.api_version.c.api_id == api_id,
                )
                .order_by(store.api_version.c.registered_at.desc())
            ).mappings()
            return [
                ApiVersionView(
                    version=item["api_version"],
                    registered_at=_time(item["registered_at"]),
                    actor=item["actor"],
                    change_note=item["change_note"],
                    status=item["status"],
                )
                for item in rows
            ]

    def register_api(
        self,
        context: TrustedExecutionContext,
        body: ApiRegistrationInput,
        key: str,
        actor_name: str,
    ) -> ApiDetailView:
        if context.action != "api.write":
            raise ToolingFailure(403, "API_SCOPE_DENIED", "当前请求超出授权动作")
        destination = self.transport.require_destination(body.method, body.path)
        if not destination.is_absolute_url:
            document = self.openapi_provider()
            operation = _json_object(
                document.get("paths", {}).get(body.path, {}).get(body.method.lower())
            )
            if operation is None:
                raise ToolingFailure(
                    409, "API_OPERATION_UNREGISTERED", "服务 OpenAPI 中没有对应方法与路径"
                )
            if operation.get("operationId") != body.operation_id:
                raise ToolingFailure(409, "API_OPERATION_MISMATCH", "操作标识与服务 OpenAPI 不一致")
        digest = parameter_digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.scope(connection, context)
            replay = self.replay(connection, context, "api.register", key, digest)
            if replay is not None:
                return self.api_detail(context, str(replay["api_id"]))
            existing = connection.execute(
                select(store.api_registry.c.api_id).where(
                    store.api_registry.c.environment_id == str(context.environment_id),
                    store.api_registry.c.organization_id == str(context.organization_id),
                    store.api_registry.c.method == body.method,
                    store.api_registry.c.path == body.path,
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise ToolingFailure(409, "API_ROUTE_CONFLICT", "相同方法与路径已登记")
            now = datetime.now(UTC)
            api_id = "API-REG-" + str(store.new_id())[:8].upper()
            connection.execute(
                store.api_registry.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    api_id=api_id,
                    revision=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    name=body.name,
                    category=body.category,
                    direction=body.direction.value,
                    project_name=body.project_name,
                    system_name=body.system,
                    method=body.method,
                    path=body.path,
                    operation_id=body.operation_id,
                    api_version=body.version,
                    stage=ApiStage.DRAFT.value,
                    owner_name=actor_name,
                    scope=body.scope,
                    description=body.description,
                    api_environment=body.environment,
                )
            )
            connection.execute(
                store.api_version.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    api_id=api_id,
                    api_version=body.version,
                    registered_at=now,
                    actor=actor_name,
                    change_note="登记接口",
                    status=STAGE_LABELS[ApiStage.DRAFT],
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=uuid4(),
                event_type="api.registered",
                object_ref=f"api:{api_id}",
                object_version=1,
                evidence=[f"api:{api_id}", f"openapi:{body.method} {body.path}"],
                outcome=Outcome.Accepted,
            )
            self.remember(
                connection,
                context,
                operation="api.register",
                key=key,
                digest=digest,
                resource_id=api_id,
                version=1,
                response={"api_id": api_id},
            )
        return self.api_detail(context, api_id)

    def api_document(
        self,
        context: TrustedExecutionContext,
        api_id: str,
        environment: str,
    ) -> ApiDocumentView:
        if environment not in API_ENVIRONMENTS:
            raise ToolingFailure(404, "API_ENVIRONMENT_UNAVAILABLE", "未登记该文档环境")
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._api_row(connection, context, api_id)
            last_row = (
                connection.execute(
                    select(store.call_record)
                    .where(
                        store.call_record.c.environment_id == str(context.environment_id),
                        store.call_record.c.organization_id == str(context.organization_id),
                        store.call_record.c.tool_id.in_(
                            select(store.tool.c.tool_id).where(
                                store.tool.c.environment_id == str(context.environment_id),
                                store.tool.c.organization_id == str(context.organization_id),
                                store.tool.c.api_id == api_id,
                            )
                        ),
                    )
                    .order_by(store.call_record.c.created_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
        document = self.openapi_provider()
        path_item = _json_object(document.get("paths", {}).get(row["path"]))
        if path_item is None:
            raise ToolingFailure(
                409, "API_OPENAPI_UNAVAILABLE", "当前接口未在服务 OpenAPI 中登记，不能生成文档"
            )
        operation = _json_object(path_item.get(row["method"].lower()))
        if operation is None:
            raise ToolingFailure(
                409, "API_OPENAPI_UNAVAILABLE", "服务 OpenAPI 中没有当前请求方法"
            )
        request_schema = _request_schema(document, operation)
        response_schema = _response_schema(document, operation)
        last_call = self._call_view(last_row) if last_row is not None else None
        request_example = _sample(request_schema, document) if request_schema else None
        if last_call is not None:
            call_request = _json_object(last_call.request)
            if call_request is not None:
                arguments = _json_object(call_request.get("arguments"))
                if arguments is not None:
                    request_example = arguments
        response_example: dict[str, Any] | None = None
        if (
            last_call is not None
            and last_call.http_status is not None
            and 200 <= last_call.http_status < 300
        ):
            response_example = _json_object(last_call.response)
        if last_call is not None and last_call.http_status is not None:
            response_note = (
                "响应示例取自最近一次真实调用记录 "
                + last_call.call_id.hex[:8]
                + "，HTTP "
                + str(last_call.http_status)
            )
        else:
            response_note = "当前接口还没有真实调用记录，响应示例保留为空"
        server = ""
        servers = _json_list(document.get("servers"))
        if servers:
            first = _json_object(servers[0])
            if first is not None:
                server = str(first.get("url", ""))
        security: list[str] = []
        permission = operation.get("x-permission")
        if isinstance(permission, str):
            security.append("x-permission: " + permission)
        security.append("身份由可信入口注入，请求需要当前范围授权")
        return ApiDocumentView(
            api_id=row["api_id"],
            name=row["name"],
            environment=environment,
            method=row["method"],
            path=row["path"],
            operation_id=str(operation.get("operationId", row["operation_id"])),
            version=row["api_version"],
            summary=str(operation.get("summary", row["name"])),
            server_url=server,
            security=security,
            request_fields=_doc_fields(request_schema),
            request_schema=request_schema or {},
            request_example=request_example,
            response_schema=response_schema,
            response_example=response_example,
            response_note=response_note,
            errors=_error_contracts(document, row["path"], row["method"]),
            last_call=last_call,
        )

    def contract_check(
        self,
        context: TrustedExecutionContext,
        api_id: str,
        body: ContractCheckInput,
    ) -> ContractCheckView:
        if body.environment not in API_ENVIRONMENTS:
            raise ToolingFailure(404, "API_ENVIRONMENT_UNAVAILABLE", "未登记该文档环境")
        with self.engine.begin() as connection:
            self.scope(connection, context)
            row = self._api_row(connection, context, api_id)
        document = self.openapi_provider()
        operation = _json_object(
            document.get("paths", {}).get(row["path"], {}).get(row["method"].lower())
        )
        if operation is None:
            raise ToolingFailure(
                409, "API_OPENAPI_UNAVAILABLE", "服务 OpenAPI 中没有当前操作，不能检查字段"
            )
        schema = _request_schema(document, operation)
        if not schema:
            return ContractCheckView(ok=True, message="当前操作没有请求正文", details=[])
        validator = _document_validator(document, schema)
        errors = sorted(validator.iter_errors(body.body), key=lambda item: list(item.path))
        if errors:
            return ContractCheckView(
                ok=False,
                message="请求字段与当前 OpenAPI 不一致",
                details=[
                    "/".join(str(part) for part in error.path) + "：" + error.message
                    for error in errors[:10]
                ],
            )
        return ContractCheckView(ok=True, message="请求字段与当前 OpenAPI 一致", details=[])

    # 业务接口，由工具调用通过服务真实路由执行。

    def read_store_metrics(
        self, context: TrustedExecutionContext, store_id: str, report_date: str,
        *, authenticated: AuthenticatedIdentity | None = None,
    ) -> dict[str, Any]:
        try:
            business_date = date.fromisoformat(report_date)
        except ValueError as error:
            raise ToolingFailure(422, "REPORT_DATE_INVALID", "业务日期格式不正确") from error
        with self.engine.begin() as connection:
            self.scope(connection, context)
            if self.grant_consumer is not None:
                if authenticated is None:
                    raise ToolingFailure(403, "TOOL_SCOPE_DENIED", "缺少当前指标读取身份")
                api = self._api_row(connection, context, "API-TOOL-METRICS")
                self.grant_consumer.authorize_api_read(
                    connection, authenticated, context, api["resource_id"], api["revision"]
                )
            row = (
                connection.execute(
                    select(store.store_metric).where(
                        store.store_metric.c.environment_id == str(context.environment_id),
                        store.store_metric.c.organization_id == str(context.organization_id),
                        store.store_metric.c.store_id == store_id,
                        store.store_metric.c.business_date == business_date,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ToolingFailure(
                    404, "METRICS_NOT_AVAILABLE", "所选门店或日期没有可用指标记录"
                )
            return {
                "store_id": row["store_id"],
                "store_name": row["store_name"],
                "report_date": row["business_date"].isoformat(),
                "sales": float(row["sales"]),
                "orders": int(row["orders"]),
                "source_version": row["source_version"],
                "watermark": _time(row["watermark"]).isoformat(),
                "simulated": self.mode == "SIMULATED",
            }

    def query_inventory(
        self, context: TrustedExecutionContext, store_id: str, product_id: str | None
    ) -> dict[str, Any]:
        with self.engine.begin() as connection:
            self.scope(connection, context)
            statement = select(store.inventory_snapshot).where(
                store.inventory_snapshot.c.environment_id == str(context.environment_id),
                store.inventory_snapshot.c.organization_id == str(context.organization_id),
                store.inventory_snapshot.c.store_id == store_id,
            )
            if product_id:
                statement = statement.where(
                    store.inventory_snapshot.c.product_id == product_id
                )
            rows = list(connection.execute(statement).mappings())
            if not rows:
                raise ToolingFailure(
                    404, "INVENTORY_NOT_AVAILABLE", "所选门店或商品没有可用库存记录"
                )
            return {
                "store_id": store_id,
                "items": [
                    {
                        "product_id": row["product_id"],
                        "product_name": row["product_name"],
                        "unit": row["unit"],
                        "batch": row["batch"],
                        "available": int(row["available"]),
                        "safety_stock": int(row["safety_stock"]),
                        "source_snapshot": row["source_snapshot"],
                        "request_revision": int(row["request_revision"]),
                    }
                    for row in rows
                ],
                "simulated": self.mode == "SIMULATED",
            }

    def create_draft(
        self, context: TrustedExecutionContext, body: dict[str, Any], actor_name: str
    ) -> dict[str, Any]:
        required = (
            "store_id",
            "product_id",
            "unit",
            "batch",
            "quantity",
            "source_snapshot",
            "request_revision",
            "idempotency_key",
        )
        missing = [name for name in required if name not in body]
        if missing:
            raise ToolingFailure(
                422, "DRAFT_ARGUMENT_MISSING", "缺少参数：" + "、".join(missing)
            )
        quantity = body["quantity"]
        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or not 1 <= quantity <= 100000
        ):
            raise ToolingFailure(422, "QUANTITY_INVALID", "补货数量需为 1–100000 的整数")
        fingerprint = parameter_digest(
            {key: value for key, value in body.items() if key != "idempotency_key"}
        )
        with self.engine.begin() as connection:
            self.scope(connection, context)
            existing = (
                connection.execute(
                    select(store.replenishment_draft).where(
                        store.replenishment_draft.c.environment_id
                        == str(context.environment_id),
                        store.replenishment_draft.c.organization_id
                        == str(context.organization_id),
                        store.replenishment_draft.c.idempotency_key
                        == body["idempotency_key"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if existing["parameter_fingerprint"] != fingerprint:
                    raise ToolingFailure(
                        409, "IDEMPOTENCY_CONFLICT", "同一幂等键对应的业务参数已经变化"
                    )
                return _draft_view(existing, reused=True)
            snapshot = (
                connection.execute(
                    select(store.inventory_snapshot).where(
                        store.inventory_snapshot.c.environment_id
                        == str(context.environment_id),
                        store.inventory_snapshot.c.organization_id
                        == str(context.organization_id),
                        store.inventory_snapshot.c.store_id == body["store_id"],
                        store.inventory_snapshot.c.product_id == body["product_id"],
                        store.inventory_snapshot.c.batch == body["batch"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if snapshot is None:
                raise ToolingFailure(
                    404, "BUSINESS_OBJECT_NOT_FOUND", "当前门店没有匹配商品，请先查询库存"
                )
            if snapshot["unit"] != body["unit"]:
                raise ToolingFailure(409, "OBJECT_MISMATCH", "单位与当前商品不一致")
            if snapshot["source_snapshot"] != body["source_snapshot"]:
                raise ToolingFailure(
                    409, "SOURCE_VERSION_STALE", "库存来源快照已经变化，请重新核查"
                )
            if int(snapshot["request_revision"]) != int(body["request_revision"]):
                raise ToolingFailure(409, "REQUEST_REVISION_STALE", "建议版本已经变化")
            draft_id = str(store.new_id())
            now = datetime.now(UTC)
            connection.execute(
                store.replenishment_draft.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    draft_id=draft_id,
                    store_id=body["store_id"],
                    store_name=snapshot["store_name"],
                    product_id=body["product_id"],
                    product_name=snapshot["product_name"],
                    unit=body["unit"],
                    batch=body["batch"],
                    quantity=quantity,
                    source_snapshot=body["source_snapshot"],
                    request_revision=int(body["request_revision"]),
                    idempotency_key=body["idempotency_key"],
                    parameter_fingerprint=fingerprint,
                    status="草稿待人工复核",
                    approval_status="未审批",
                    business_status="尚未提交原系统",
                    created_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self.write_audit(
                connection,
                context,
                resource_id=UUID(draft_id),
                event_type="replenishment.draft.created",
                object_ref=f"draft:{draft_id}",
                object_version=1,
                evidence=[f"draft:{draft_id}", f"parameter:{fingerprint}"],
                outcome=Outcome.Succeeded,
            )
            row = (
                connection.execute(
                    select(store.replenishment_draft).where(
                        store.replenishment_draft.c.draft_id == draft_id
                    )
                )
                .mappings()
                .one()
            )
            return _draft_view(row, reused=False)


def _draft_view(row: Any, *, reused: bool) -> dict[str, Any]:
    return {
        "draft_id": row["draft_id"],
        "store_id": row["store_id"],
        "store_name": row["store_name"],
        "product_id": row["product_id"],
        "product_name": row["product_name"],
        "unit": row["unit"],
        "batch": row["batch"],
        "quantity": int(row["quantity"]),
        "source_snapshot": row["source_snapshot"],
        "request_revision": int(row["request_revision"]),
        "status": row["status"],
        "approval_status": row["approval_status"],
        "business_status": row["business_status"],
        "created_at": _time(row["created_at"]).isoformat(),
        "reused": reused,
    }


def _direction(row: Any) -> ApiDirection:
    return ApiDirection(row["direction"])


def _path_names(path: str) -> list[str]:
    names: list[str] = []
    remainder = path
    while "{" in remainder and "}" in remainder:
        start = remainder.index("{")
        end = remainder.index("}", start)
        names.append(remainder[start + 1 : end])
        remainder = remainder[end + 1 :]
    return names


def _fill_path(path: str, arguments: dict[str, Any]) -> str:
    result = path
    for name in _path_names(path):
        if name not in arguments:
            raise ToolingFailure(422, "PATH_ARGUMENT_MISSING", "缺少路径参数：" + name)
        value = str(arguments[name])
        if value in {"", ".", ".."} or "/" in value or "\\" in value:
            raise ToolingFailure(422, "PATH_ARGUMENT_INVALID", "路径参数必须是单一片段")
        result = result.replace("{" + name + "}", quote(value, safe=""))
    return result


def _request_schema(
    document: dict[str, Any], operation: dict[str, Any]
) -> dict[str, Any] | None:
    body = _json_object(operation.get("requestBody"))
    if body is not None:
        content = _json_object(body.get("content"))
        if content is not None:
            for value in content.values():
                media = _json_object(value)
                if media is None:
                    continue
                schema = _json_object(media.get("schema"))
                if schema is not None:
                    return schema
    parameters = _json_list(operation.get("parameters"))
    if parameters:
        properties: dict[str, Any] = {}
        required: list[str] = []
        for parameter in parameters:
            item = _json_object(parameter)
            if item is None:
                continue
            schema = _json_object(item.get("schema"))
            if schema is None:
                schema = {"type": "string"}
            properties[str(item.get("name"))] = schema
            if item.get("required"):
                required.append(str(item.get("name")))
        return {"type": "object", "properties": properties, "required": required}
    return None


def _response_schema(
    document: dict[str, Any], operation: dict[str, Any]
) -> dict[str, Any] | None:
    responses = _json_object(operation.get("responses"))
    if responses is None:
        return None
    success = _json_object(responses.get("200")) or _json_object(responses.get("201"))
    if success is None:
        return None
    content = _json_object(success.get("content"))
    if content is None:
        return None
    for value in content.values():
        media = _json_object(value)
        if media is None:
            continue
        schema = _json_object(media.get("schema"))
        if schema is not None:
            return schema
    return None


def _doc_fields(schema: dict[str, Any] | None) -> list[DocField]:
    if not schema:
        return []
    fields = schema_fields(schema)
    return [
        DocField(
            name=item.name,
            type=item.type,
            required=item.required,
            description=item.constraint,
        )
        for item in fields
    ]


def _sample(schema: dict[str, Any], document: dict[str, Any], depth: int = 0) -> Any:
    if depth > 6:
        return None
    reference = schema.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/"):
        target: Any = document
        for part in reference[2:].split("/"):
            if isinstance(target, dict):
                target = cast(dict[str, Any], target).get(part)
        if isinstance(target, dict):
            return _sample(cast(dict[str, Any], target), document, depth + 1)
        return None
    if "const" in schema:
        return schema["const"]
    enum = _json_list(schema.get("enum"))
    if enum:
        return enum[0]
    if "default" in schema:
        return schema["default"]
    if "example" in schema:
        return schema["example"]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        properties = _json_object(schema.get("properties"))
        if properties is None:
            return {}
        result: dict[str, Any] = {}
        for name, value in properties.items():
            item = _json_object(value)
            if item is not None:
                result[name] = _sample(item, document, depth + 1)
        return result
    if kind == "array":
        items = _json_object(schema.get("items"))
        return [] if items is None else [_sample(items, document, depth + 1)]
    if kind == "integer":
        return int(schema.get("minimum", 0))
    if kind == "number":
        return float(schema.get("minimum", 0))
    if kind == "boolean":
        return False
    if kind == "string":
        return "string"
    return None


def _document_validator(
    document: dict[str, Any], schema: dict[str, Any]
) -> JsonSchemaValidator:
    resource = Resource(contents=document, specification=DRAFT202012)
    registry: SchemaRegistry = SchemaRegistry().with_resource(
        uri="", resource=resource
    )
    validator_class = validator_for(schema)
    return validator_class(schema, registry=registry)


def _error_contracts(
    document: dict[str, Any], path: str, method: str
) -> list[ApiErrorContract]:
    operation = _json_object(
        document.get("paths", {}).get(path, {}).get(method.lower())
    )
    if operation is None:
        return []
    responses = _json_object(operation.get("responses"))
    if responses is None:
        return []
    meanings = {
        "400": "请求内容不完整",
        "401": "身份或令牌无效",
        "403": "当前范围没有该操作授权",
        "404": "对象或固定版本不存在",
        "409": "幂等键、版本或业务状态冲突",
        "422": "参数与当前 Schema 不一致",
        "429": "调用额度已经用尽",
        "500": "服务内部处理失败",
        "503": "上游服务不可用，写入结果可能未知",
    }
    handling = {
        "400": "按返回字段补齐后重新提交，不创建业务写入",
        "401": "重新认证，不扩大范围",
        "403": "申请匹配资源范围的授权",
        "404": "核对编号与当前可用对象",
        "409": "读取原记录与版本后决定新请求",
        "422": "修正参数，不执行下游",
        "429": "遵守 Retry-After，必要时申请额度",
        "500": "保留请求编号并联系服务负责人",
        "503": "先查询原 request_id 回执，不直接重发写入",
    }
    contracts: list[ApiErrorContract] = []
    for status, value in responses.items():
        if status not in meanings:
            continue
        item = _json_object(value)
        description = item.get("description") if item is not None else None
        contracts.append(
            ApiErrorContract(
                status=str(status),
                meaning=str(description or meanings[status]),
                handling=handling[status],
            )
        )
    return contracts


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
    audit: AuditStore,
    policies: RetentionPolicySource,
) -> None:
    """登记模拟环境的门店数据、接口、工具与 MCP 服务，重复执行保持原记录。"""
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    context = TrustedExecutionContext(
        environment_id=environment_id,
        organization_id=organization_id,
        resource_id=uuid4(),
        action="tool.write",
        purpose="SIMULATED-FR09-SEED",
        initiator_id=actor_id,
        executor_id=actor_id,
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=now,
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": environment, "organization": organization},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.tool)
            .where(
                store.tool.c.environment_id == environment,
                store.tool.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        metrics = [
            ("GZ-TH-0248", "广州天河体育西店", date(2026, 11, 7), Decimal("86420.00"), 1100),
            ("FS-CC-0032", "佛山禅城祖庙店", date(2026, 11, 7), Decimal("52180.00"), 642),
            ("GZ-YX-0186", "广州越秀中山店", date(2026, 11, 7), Decimal("93140.00"), 1286),
        ]
        for store_id, store_name, day, sales, orders in metrics:
            connection.execute(
                store.store_metric.insert().values(
                    **scope,
                    store_id=store_id,
                    store_name=store_name,
                    business_date=day,
                    sales=sales,
                    orders=orders,
                    source_version="SIMULATED-ERP-SALES-20261107",
                    watermark=datetime(2026, 11, 7, 10, 25, tzinfo=UTC),
                    updated_at=now,
                )
            )
        inventory = [
            (
                "GZ-TH-0248",
                "广州天河体育西店",
                "SKU-100248",
                "维生素C片",
                "盒",
                "LOT-261005",
                24,
                80,
                "SNAP-INV-0248-v1",
                1,
            ),
            (
                "FS-CC-0032",
                "佛山禅城祖庙店",
                "SKU-100246",
                "电子体温计",
                "支",
                "LOT-261006",
                8,
                30,
                "SNAP-INV-0246-v1",
                1,
            ),
            (
                "GZ-YX-0186",
                "广州越秀中山店",
                "SKU-100247",
                "医用外科口罩",
                "盒",
                "LOT-260912",
                320,
                120,
                "SNAP-INV-0247-v1",
                1,
            ),
        ]
        for (
            store_id,
            store_name,
            product_id,
            product_name,
            unit,
            batch,
            available,
            safety,
            snapshot,
            revision,
        ) in inventory:
            connection.execute(
                store.inventory_snapshot.insert().values(
                    **scope,
                    store_id=store_id,
                    store_name=store_name,
                    product_id=product_id,
                    product_name=product_name,
                    unit=unit,
                    batch=batch,
                    available=available,
                    safety_stock=safety,
                    source_snapshot=snapshot,
                    request_revision=revision,
                    updated_at=now,
                )
            )
        apis = [
            (
                "API-TOOL-METRICS",
                "查询门店经营指标",
                "经营分析",
                ApiDirection.PLATFORM,
                "门店经营日报",
                "ERP 经营数据",
                "GET",
                "/api/v1/tooling/business/stores/{store_id}/metrics",
                "readStoreMetrics",
                "v1.7.0",
                ApiStage.PUBLISHED,
                "赵诚",
                "metrics:read / inventory:read",
                "按门店与业务日期读取经营汇总、来源版本与数据水位。",
            ),
            (
                "API-TOOL-INVENTORY",
                "查询门店库存",
                "库存供应链",
                ApiDirection.PLATFORM,
                "库存异常助手",
                "ERP 库存",
                "POST",
                "/api/v1/tooling/business/inventory/query",
                "queryStoreInventory",
                "v2.8.0",
                ApiStage.PUBLISHED,
                "赵诚",
                "inventory:read",
                "读取门店商品的可用库存、批次、单位与来源快照。",
            ),
            (
                "API-TOOL-DRAFT",
                "创建补货草稿",
                "库存供应链",
                ApiDirection.PLATFORM,
                "库存异常助手",
                "ERP 采购",
                "POST",
                "/api/v1/tooling/business/replenishment-drafts",
                "createReplenishmentDraft",
                "v1.6.0",
                ApiStage.PENDING_VERIFICATION,
                "赵诚",
                "replenishment:draft",
                "按门店、商品、单位、批次与来源快照创建补货草稿，不提交原系统审批。",
            ),
        ]
        for api in apis:
            (
                api_id,
                name,
                category,
                direction,
                project_name,
                system_name,
                method,
                path,
                operation_id,
                version,
                stage,
                owner,
                api_scope,
                description,
            ) = api
            connection.execute(
                store.api_registry.insert().values(
                    **scope,
                    api_id=api_id,
                    revision=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                    name=name,
                    category=category,
                    direction=direction.value,
                    project_name=project_name,
                    system_name=system_name,
                    method=method,
                    path=path,
                    operation_id=operation_id,
                    api_version=version,
                    stage=stage.value,
                    owner_name=owner,
                    scope=api_scope,
                    description=description,
                    api_environment="测试环境",
                )
            )
            connection.execute(
                store.api_version.insert().values(
                    **scope,
                    api_id=api_id,
                    api_version=version,
                    registered_at=now,
                    actor=owner,
                    change_note="登记当前接口版本与来源字段",
                    status=STAGE_LABELS[stage],
                )
            )
        tools = [
            (
                "TOOL-METRICS",
                "查询经营指标",
                "经营分析",
                "ERP 经营数据",
                ToolProtocol.REST,
                "readStoreMetrics",
                ToolMode.READ,
                "v1.7.0",
                ToolStatus.ENABLED,
                "metrics:read",
                "广东授权门店",
                "ERP-READ",
                "API-TOOL-METRICS",
                {
                    "type": "object",
                    "properties": {
                        "store_id": {"type": "string", "minLength": 1},
                        "report_date": {"type": "string", "format": "date"},
                    },
                    "required": ["store_id", "report_date"],
                    "additionalProperties": False,
                },
            ),
            (
                "TOOL-INVENTORY",
                "查询门店库存",
                "库存供应链",
                "ERP 库存",
                ToolProtocol.REST,
                "queryStoreInventory",
                ToolMode.READ,
                "v2.8.0",
                ToolStatus.ENABLED,
                "inventory:read",
                "广东授权门店",
                "ERP-READ",
                "API-TOOL-INVENTORY",
                {
                    "type": "object",
                    "properties": {
                        "store_id": {"type": "string", "minLength": 1},
                        "product_id": {"type": "string", "minLength": 1},
                    },
                    "required": ["store_id"],
                    "additionalProperties": False,
                },
            ),
            (
                "TOOL-REPLENISH",
                "创建补货草稿",
                "库存供应链",
                "ERP 采购",
                ToolProtocol.MCP,
                "create_replenishment_draft",
                ToolMode.WRITE,
                "v1.6.0",
                ToolStatus.ENABLED,
                "replenishment:draft",
                "本次已确认业务对象",
                "ERP-DRAFT",
                "API-TOOL-DRAFT",
                {
                    "type": "object",
                    "properties": {
                        "store_id": {"type": "string", "minLength": 1},
                        "product_id": {"type": "string", "minLength": 1},
                        "unit": {"type": "string", "minLength": 1},
                        "batch": {"type": "string", "minLength": 1},
                        "quantity": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 100000,
                        },
                        "source_snapshot": {"type": "string", "minLength": 1},
                        "request_revision": {"type": "integer", "minimum": 1},
                        "idempotency_key": {
                            "type": "string",
                            "minLength": 8,
                            "maxLength": 160,
                        },
                    },
                    "required": [
                        "store_id",
                        "product_id",
                        "unit",
                        "batch",
                        "quantity",
                        "source_snapshot",
                        "request_revision",
                        "idempotency_key",
                    ],
                    "additionalProperties": False,
                },
            ),
        ]
        service_id = str(UUID(int=7))
        for (
            tool_id,
            name,
            category,
            system_name,
            protocol,
            operation,
            mode,
            version,
            status,
            tool_scope,
            resource_scope,
            credential,
            api_id,
            input_schema,
        ) in tools:
            connection.execute(
                store.tool.insert().values(
                    **scope,
                    tool_id=tool_id,
                    revision=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                    name=name,
                    category=category,
                    system_name=system_name,
                    protocol=protocol.value,
                    operation=operation,
                    mode=mode.value,
                    tool_version=version,
                    status=status.value,
                    scope=tool_scope,
                    resource_scope=resource_scope,
                    credential_ref=credential,
                    owner_name="赵诚",
                    api_id=api_id,
                    mcp_service_id=service_id if tool_id != "TOOL-METRICS" else None,
                    endpoint=None,
                    input_schema=input_schema,
                    output_schema={"type": "object"},
                    policy={
                        "write_mode": (
                            "confirm_and_approval"
                            if mode is ToolMode.WRITE
                            else "read_only"
                        ),
                        "resource_scope": resource_scope,
                        "credential_ref": credential,
                        "approval_required": mode is ToolMode.WRITE,
                        "idempotency_key_field": "idempotency_key",
                        "result_query": "按业务幂等键读取原调用记录",
                        "postcondition": "源系统返回业务编号与当前状态",
                        "parameter_consistency": "来源版本 + 产物版本 + 参数指纹",
                    },
                    verification_state=VerificationState.NOT_RUN.value,
                )
            )
            connection.execute(
                store.tool_version.insert().values(
                    **scope,
                    tool_id=tool_id,
                    tool_version=version,
                    registered_at=now,
                    actor="赵诚",
                    change_note="登记当前工具版本与输入定义",
                    status=status.value,
                )
            )
        drafts = [
            (
                "TOOL-FULFILLMENT",
                "履约回执查询",
                "库存供应链",
                "ERP 履约",
                ToolProtocol.REST,
                "readFulfillmentReceipt",
                "v1.4.0",
                "v1.4.0",
                ToolStatus.DRAFT,
                "fulfillment:read",
                "广东授权门店",
                "ERP-READ",
                "待登记执行接口",
            ),
            (
                "TOOL-TICKET",
                "工单转交",
                "客户服务",
                "CRM 工单",
                ToolProtocol.MCP,
                "transfer_ticket",
                "v1.9.0",
                "v1.9.0",
                ToolStatus.DISABLED,
                "ticket:write",
                "客服授权队列",
                "CRM-WRITE",
                "待登记原系统审批条件",
            ),
            (
                "TOOL-NOTIFY",
                "企业消息发送",
                "协作通知",
                "企业消息",
                ToolProtocol.MCP,
                "send_message",
                "v1.2.0",
                "v1.2.0",
                ToolStatus.DRAFT,
                "message:send",
                "本次确认接收人",
                "MSG-WRITE",
                "待登记接收人范围",
            ),
            (
                "TOOL-RETRIEVE",
                "知识资料检索",
                "知识服务",
                "知识工作空间",
                ToolProtocol.MCP,
                "retrieve_knowledge",
                "v3.2.0",
                "v3.2.0",
                ToolStatus.VERIFIED,
                "knowledge:retrieve",
                "岗位与文档生效期",
                "KNOWLEDGE-READ",
                "待登记检索范围",
            ),
            (
                "TOOL-DESKTOP",
                "桌面业务填报",
                "桌面操作",
                "本地执行",
                ToolProtocol.MCP,
                "request_desktop_action",
                "v1.1.0",
                "v1.1.0",
                ToolStatus.DISABLED,
                "desktop:act",
                "本次授权窗口与字段",
                "DESKTOP-ACT",
                "待登记本地执行路径",
            ),
            (
                "TOOL-SQL",
                "只读经营查询",
                "经营分析",
                "数仓",
                ToolProtocol.REST,
                "readAnalyticsQuery",
                "v2.0.0",
                "v2.0.0",
                ToolStatus.DRAFT,
                "analytics:read",
                "广东运营中心",
                "DW-READ",
                "待登记查询接口",
            ),
            (
                "TOOL-OCR",
                "资质文件提取",
                "资料处理",
                "内容处理",
                ToolProtocol.REST,
                "extractQualification",
                "v1.5.0",
                "v1.5.0",
                ToolStatus.DRAFT,
                "document:extract",
                "采购质量授权材料",
                "OCR-READ",
                "待登记解析接口",
            ),
            (
                "TOOL-A2A",
                "采购预测协作",
                "库存供应链",
                "Agent 协作",
                ToolProtocol.MCP,
                "request_forecast",
                "v1.0.0",
                "v1.0.0",
                ToolStatus.DISABLED,
                "forecast:read",
                "库存与采购范围",
                "A2A-READ",
                "待登记协作端点",
            ),
            (
                "TOOL-REFUND",
                "退款状态查询",
                "客户服务",
                "财务中心",
                ToolProtocol.REST,
                "readRefundStatus",
                "v1.3.0",
                "v1.3.0",
                ToolStatus.DRAFT,
                "refund:read",
                "财务管理范围",
                "FIN-READ",
                "待登记查询接口",
            ),
        ]
        for (
            tool_id,
            name,
            category,
            system_name,
            protocol,
            operation,
            version,
            _tool_version,
            status,
            tool_scope,
            resource_scope,
            credential,
            note,
        ) in drafts:
            connection.execute(
                store.tool.insert().values(
                    **scope,
                    tool_id=tool_id,
                    revision=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                    name=name,
                    category=category,
                    system_name=system_name,
                    protocol=protocol.value,
                    operation=operation,
                    mode=(
                        ToolMode.WRITE.value
                        if tool_id in {"TOOL-TICKET", "TOOL-NOTIFY", "TOOL-DESKTOP"}
                        else ToolMode.READ.value
                    ),
                    tool_version=version,
                    status=status.value,
                    scope=tool_scope,
                    resource_scope=resource_scope,
                    credential_ref=credential,
                    owner_name="赵诚",
                    api_id=None,
                    mcp_service_id=None,
                    endpoint=None,
                    input_schema={"type": "object", "properties": {}},
                    output_schema={"type": "object"},
                    policy={
                        "write_mode": (
                            "confirm_and_approval"
                            if tool_id in {"TOOL-TICKET", "TOOL-NOTIFY", "TOOL-DESKTOP"}
                            else "read_only"
                        ),
                        "resource_scope": resource_scope,
                        "credential_ref": credential,
                        "approval_required": tool_id
                        in {"TOOL-TICKET", "TOOL-NOTIFY", "TOOL-DESKTOP"},
                        "idempotency_key_field": "idempotency_key",
                        "result_query": note,
                        "postcondition": note,
                        "parameter_consistency": "来源版本 + 产物版本 + 参数指纹",
                    },
                    verification_state=VerificationState.NOT_RUN.value,
                )
            )
            connection.execute(
                store.tool_version.insert().values(
                    **scope,
                    tool_id=tool_id,
                    tool_version=version,
                    registered_at=now,
                    actor="赵诚",
                    change_note=note,
                    status=status.value,
                )
            )
        connection.execute(
            store.mcp_service.insert().values(
                **scope,
                service_id=service_id,
                name="门店业务 MCP",
                protocol_version="2026-07-28",
                transport="StreamableHTTP",
                endpoint=INTERNAL_TOOLING_ORIGIN + INTERNAL_MCP_PATH,
                command="npx @senly/store-mcp",
                credential_ref="MCP-STORE",
                scope="ReadOnly",
                test_role="未确认",
                supported_versions=["2026-07-28", "2025-11-25"],
                status="Active",
                revision=1,
                created_at=now,
                created_by=str(actor_id),
                updated_at=now,
            )
        )
        connection.execute(
            store.resource_document.insert().values(
                **scope,
                uri="knowledge://operations/v3.2",
                title="运营手册",
                mime_type="text/markdown",
                body=(
                    "# 运营手册\n\n## 日报复核\n"
                    "核对销售、退款、来源版本与门店归属。\n\n## 补货草稿\n"
                    "单位、批次、来源快照与建议版本必须同时核对。"
                ),
                document_version="v3.2",
                updated_at=now,
            )
        )
        prompts = [
            (
                "daily_report",
                "经营日报",
                "根据门店与日期构建经营分析提示词",
                ["store_id", "report_date"],
                "根据 {{store_id}} 的 {{report_date}} 经营数据生成摘要，并提供资料引用。",
            ),
            (
                "inventory_review",
                "库存异常核查",
                "核对库存差异与审批条件",
                ["store_id"],
                "核对 {{store_id}} 的库存差异、来源快照与审批条件。",
            ),
        ]
        for name, title, description, arguments, content in prompts:
            connection.execute(
                store.prompt_template.insert().values(
                    **scope,
                    name=name,
                    title=title,
                    description=description,
                    arguments=arguments,
                    content=content,
                    updated_at=now,
                )
            )
        grants = [
            (
                "API-TOOL-METRICS",
                "门店经营日报",
                "门店经营日报 服务端",
                "生产环境",
                "metrics:read",
                120,
                Decimal("200.00"),
                date(2026, 12, 31),
                GrantStatus.GRANTED,
                "赵诚",
                "陈嘉宁",
                "API-REPORT-CONSUMER",
                "业务侧栏按单据触发运行",
            ),
            (
                "API-TOOL-METRICS",
                "库存异常助手",
                "库存异常助手 服务端",
                "测试环境",
                "metrics:read",
                120,
                Decimal("200.00"),
                date(2026, 12, 31),
                GrantStatus.PENDING,
                "李文",
                None,
                None,
                "联调阶段读取指标",
            ),
        ]
        for (
            api_id,
            project_name,
            consumer,
            grant_environment,
            grant_scope,
            rpm,
            budget,
            expires,
            status,
            applicant,
            reviewer,
            credential,
            reason,
        ) in grants:
            connection.execute(
                store.access_grant.insert().values(
                    **scope,
                    grant_id=str(store.new_id()),
                    api_id=api_id,
                    project_name=project_name,
                    consumer=consumer,
                    grant_environment=grant_environment,
                    scope=grant_scope,
                    rpm=rpm,
                    daily_budget=budget,
                    expires_at=expires,
                    status=status.value,
                    applicant=applicant,
                    reviewer=reviewer,
                    credential_ref=credential,
                    reason=reason,
                    history=[
                        {
                            "at": now.isoformat(),
                            "actor": applicant,
                            "action": "提交申请",
                            "reason": reason,
                        }
                    ],
                    created_at=now,
                    updated_at=now,
                )
            )
        policy = policies.current(context)
        roots = dict.fromkeys([policy.source_ref, "tool:seed-reference"])
        audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=uuid4(),
                event_type="tool.registered",
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=now,
                object_ref="tool:seed-reference",
                object_version="1",
                outcome=Outcome.Accepted,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
