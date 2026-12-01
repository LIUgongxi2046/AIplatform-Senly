from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select, text

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.tooling import store
from senly.tooling.models import (
    ApiDirection,
    ApiStage,
    GrantStatus,
    ToolMode,
    ToolProtocol,
    ToolStatus,
    VerificationState,
)
from senly.tooling.transport import INTERNAL_MCP_PATH, INTERNAL_TOOLING_ORIGIN

STAGE_LABELS = {
    ApiStage.DRAFT: "草稿",
    ApiStage.PENDING_VERIFICATION: "待核查",
    ApiStage.PUBLISHED: "已发布",
    ApiStage.RETAINED: "保留旧版",
}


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
