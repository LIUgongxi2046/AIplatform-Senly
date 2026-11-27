import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.operations import store
from senly.operations.api import install_operations
from senly.operations.models import (
    ApprovalDecisionRecord,
    ApprovalSubmission,
    ApproverOption,
    InventoryFact,
    MetricAggregate,
    MetricPoint,
    MetricQuality,
    MetricRequest,
    MetricSnapshot,
    MetricStoreOption,
    MetricStoreRow,
)
from senly.operations.service import OperationsFailure
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")

STORE_A = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
STORE_B = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
STORE_C = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
STORE_D = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")

AS_OF = datetime(2026, 11, 7, 10, 25, tzinfo=UTC)
_schemas_cache: SchemaRegistry | None = None


def schemas() -> SchemaRegistry:
    global _schemas_cache
    if _schemas_cache is None:
        documents = {
            path.name: json.loads(path.read_text())
            for path in (ROOT / "design/lld").glob("*.schema.json")
            if path.name != "sample.schema.json"
        }
        _schemas_cache = SchemaRegistry(
            documents["governance.schema.json"],
            [
                document
                for name, document in documents.items()
                if name != "governance.schema.json"
            ],
        )
    return _schemas_cache


CASE_IDS = {
    "INV-0248": UUID("48000000-0000-4000-8000-000000000248"),
    "INV-0247": UUID("47000000-0000-4000-8000-000000000247"),
    "INV-0246": UUID("46000000-0000-4000-8000-000000000246"),
    "INV-0245": UUID("45000000-0000-4000-8000-000000000245"),
    "INV-0244": UUID("44000000-0000-4000-8000-000000000244"),
}


class SimulatedMetricSource:
    def __init__(self) -> None:
        self.calls = 0
        self.quality = MetricQuality.VERIFIED
        self.unauthorized_stores: set[str] = set()
        self.version = "erp-sales-20261107-1025"

    def __call__(
        self, context: TrustedExecutionContext, request: MetricRequest
    ) -> MetricSnapshot:
        del context
        self.calls += 1
        if set(request.store_ids) & self.unauthorized_stores:
            raise OperationsFailure(403, "METRIC_SCOPE_DENIED", "当前范围无权读取该门店")
        stale = request.from_date < date(2026, 10, 25) or request.to_date > date(2026, 11, 7)
        quality = MetricQuality.STALE if stale else self.quality
        missing = "所选周期超过已核查数据水位" if stale else None
        all_stores = [
            (STORE_A, "广州天河体育西店", Decimal("86420"), Decimal("1100"), "+12.4%", "正常"),
            (STORE_B, "广州越秀中山店", Decimal("74680"), Decimal("1032"), "+8.2%", "正常"),
            (STORE_C, "佛山禅城祖庙店", Decimal("62180"), Decimal("911"), "−2.6%", "需关注"),
            (STORE_D, "东莞南城鸿福店", Decimal("58460"), Decimal("768"), "+6.8%", "正常"),
        ]
        if set(request.store_ids).difference(str(item[0]) for item in all_stores):
            raise OperationsFailure(403, "METRIC_SCOPE_DENIED", "当前范围无权读取该门店")
        selected = (
            all_stores
            if not request.store_ids
            else [item for item in all_stores if str(item[0]) in request.store_ids]
        )
        net_sales = sum((item[2] for item in selected), Decimal(0))
        orders = sum((item[3] for item in selected), Decimal(0))
        gross_margin = Decimal("28.6")
        return MetricSnapshot(
            data_as_of=AS_OF,
            source_version=self.version,
            metric_version="v1.6",
            mapping_version="map-2026.11",
            quality_state=quality,
            missing_reason=missing,
            stores=[
                MetricStoreOption(store_id=str(STORE_A), store_name="广州天河体育西店"),
                MetricStoreOption(store_id=str(STORE_B), store_name="广州越秀中山店"),
                MetricStoreOption(store_id=str(STORE_C), store_name="佛山禅城祖庙店"),
                MetricStoreOption(store_id=str(STORE_D), store_name="东莞南城鸿福店"),
            ],
            metrics=[
                MetricAggregate(
                    code="net_sales",
                    label="净销售额",
                    unit="元",
                    precision=2,
                    formula="销售实收金额 − 已完成退款金额",
                    source="ERP 销售结算",
                    value=net_sales,
                    numerator=net_sales,
                    denominator=None,
                    delta="+8.6%",
                    quality_state=quality,
                ),
                MetricAggregate(
                    code="orders",
                    label="成交订单",
                    unit="笔",
                    precision=0,
                    formula="已完成支付且未全额退款的订单数",
                    source="ERP 销售结算",
                    value=orders,
                    numerator=orders,
                    denominator=None,
                    delta="+6.2%",
                    quality_state=quality,
                ),
                MetricAggregate(
                    code="average_order_value",
                    label="客单价",
                    unit="元",
                    precision=2,
                    formula="净销售额 ÷ 成交订单数",
                    source="ERP 销售结算",
                    value=(net_sales / orders).quantize(Decimal("0.01")),
                    numerator=net_sales,
                    denominator=orders,
                    delta="+2.3%",
                    quality_state=quality,
                ),
                MetricAggregate(
                    code="gross_margin",
                    label="毛利率",
                    unit="%",
                    precision=1,
                    formula="(净销售额 − 销售成本) ÷ 净销售额",
                    source="ERP 销售结算",
                    value=gross_margin,
                    numerator=None,
                    denominator=None,
                    delta="+0.8%",
                    quality_state=quality,
                ),
            ],
            ranking=[
                MetricStoreRow(
                    store_id=str(item[0]),
                    store_name=item[1],
                    value=item[2],
                    order_value=item[3],
                    delta=item[4],
                    status=item[5],
                )
                for item in selected
            ],
            trend=[
                MetricPoint(label=label, value=value)
                for label, value in [
                    ("11-01", Decimal("21642")),
                    ("11-02", Decimal("23418")),
                    ("11-03", Decimal("22864")),
                    ("11-04", Decimal("24868")),
                    ("11-05", Decimal("26428")),
                    ("11-06", Decimal("27264")),
                    ("11-07", Decimal("28462")),
                ]
            ],
        )


def inventory_fact(
    *,
    case_number: str,
    product: str,
    store: str,
    exception_type: str,
    stock: str,
    safety: str,
    unit: str,
    batch: str,
    daily: str,
    price: str,
    owner: UUID,
    owner_name: str,
    store_id: str,
    version: str = "wms-20261107-1024",
    case_id: UUID | None = None,
) -> InventoryFact:
    return InventoryFact(
        case_id=case_id or CASE_IDS[case_number],
        case_number=case_number,
        sku=f"SKU-{case_number[-4:]}",
        product_name=product,
        store_id=store_id,
        store_name=store,
        exception_type=exception_type,
        current_stock=Decimal(stock),
        safety_stock=Decimal(safety),
        unit=unit,
        batch=batch,
        daily_sales=Decimal(daily),
        unit_price=Decimal(price),
        data_as_of=AS_OF,
        source="WMS / ERP",
        source_version=version,
        rule_version="RULE-INV-1.0",
        owner_id=owner,
        owner_name=owner_name,
    )


class SimulatedInventorySource:
    def __init__(self) -> None:
        self.facts: dict[UUID, InventoryFact] = {
            CASE_IDS["INV-0248"]: inventory_fact(
                case_number="INV-0248",
                product="维生素C片",
                store="广州天河体育西店",
                exception_type="库存不足",
                stock="24",
                safety="80",
                unit="盒",
                batch="LOT-261005",
                daily="12",
                price="12.0",
                owner=MANAGER,
                owner_name="SIMULATED管理",
                store_id=str(STORE_A),
            ),
            CASE_IDS["INV-0247"]: inventory_fact(
                case_number="INV-0247",
                product="医用外科口罩",
                store="广州越秀中山店",
                exception_type="周转缓慢",
                stock="320",
                safety="120",
                unit="盒",
                batch="LOT-261004",
                daily="4",
                price="8.5",
                owner=MANAGER,
                owner_name="SIMULATED管理",
                store_id=str(STORE_B),
            ),
            CASE_IDS["INV-0246"]: inventory_fact(
                case_number="INV-0246",
                product="电子体温计",
                store="佛山禅城祖庙店",
                exception_type="库存不足",
                stock="8",
                safety="30",
                unit="支",
                batch="LOT-261006",
                daily="3",
                price="45.0",
                owner=EMPLOYEE,
                owner_name="SIMULATED员工",
                store_id="cccccccc-cccc-4ccc-8ccc-cccccccccccc",
            ),
            CASE_IDS["INV-0245"]: inventory_fact(
                case_number="INV-0245",
                product="棉签",
                store="广州天河体育西店",
                exception_type="批次临期",
                stock="65",
                safety="40",
                unit="包",
                batch="LOT-261005",
                daily="9",
                price="3.2",
                owner=MANAGER,
                owner_name="SIMULATED管理",
                store_id=str(STORE_A),
            ),
            CASE_IDS["INV-0244"]: inventory_fact(
                case_number="INV-0244",
                product="医用纱布",
                store="东莞南城鸿福店",
                exception_type="库存不足",
                stock="16",
                safety="60",
                unit="包",
                batch="LOT-261003",
                daily="6",
                price="6.8",
                owner=OTHER,
                owner_name="SIMULATED其他",
                store_id="dddddddd-dddd-4ddd-8ddd-dddddddddddd",
            ),
        }

    def list(self, context: TrustedExecutionContext) -> list[InventoryFact]:
        del context
        return list(self.facts.values())

    def read(self, context: TrustedExecutionContext, case_id: UUID) -> InventoryFact:
        del context
        fact = self.facts.get(case_id)
        if fact is None:
            raise OperationsFailure(404, "INVENTORY_CASE_UNAVAILABLE", "库存服务没有对应异常")
        return fact

    def advance(
        self,
        case_id: UUID,
        *,
        stock: str | None = None,
        version: str | None = None,
        unit: str | None = None,
        batch: str | None = None,
    ) -> None:
        fact = self.facts[case_id]
        self.facts[case_id] = fact.model_copy(
            update={
                "current_stock": (
                    fact.current_stock if stock is None else Decimal(stock)
                ),
                "source_version": fact.source_version if version is None else version,
                "unit": fact.unit if unit is None else unit,
                "batch": fact.batch if batch is None else batch,
            }
        )


class SimulatedApprovalAuthority:
    def __init__(self) -> None:
        self.submissions = 0
        self.decisions = 0
        self.reject_next = False
        self.validity_override: datetime | None = None

    def submit(
        self,
        context: TrustedExecutionContext,
        *,
        fact: InventoryFact,
        quantity: Decimal,
        unit: str,
        approver_id: UUID,
        valid_until: datetime,
        reason: str,
    ) -> ApprovalSubmission:
        del context, approver_id, reason
        self.submissions += 1
        expires = self.validity_override or valid_until
        return ApprovalSubmission(
            external_ref=f"APVX-{self.submissions:04d}",
            approval_number=f"APP-1107-{248 + self.submissions:04d}",
            submitted_at=datetime.now(UTC),
            valid_until=expires,
            resource_check=(
                f"中心仓可用库存可以覆盖 {quantity} {unit}；"
                f"当前门店可用 {fact.current_stock} {unit}"
            ),
        )

    def decide(
        self,
        context: TrustedExecutionContext,
        *,
        external_ref: str,
        decision: str,
        reason: str,
        authority_ref: str,
    ) -> ApprovalDecisionRecord:
        del context, external_ref
        self.decisions += 1
        rejected = self.reject_next or decision == "reject"
        return ApprovalDecisionRecord(
            decision="reject" if rejected else "approve",
            authority_ref=authority_ref,
            decided_at=datetime.now(UTC),
            authority_name="SIMULATED原审批岗位",
            reason=reason,
        )

    def approvers(
        self, context: TrustedExecutionContext, case_id: UUID
    ) -> list[ApproverOption]:
        del context, case_id
        return [
            ApproverOption(
                approver_id=MANAGER,
                approver_name="SIMULATED管理",
                position="供应链审批岗位",
            )
        ]


class OperationsEnvironment:
    def __init__(
        self,
        engine: Engine,
        client: TestClient,
        environment_id: UUID,
        organization_id: UUID,
        policy_id: UUID,
        metrics: SimulatedMetricSource,
        inventory: SimulatedInventorySource,
        authority: SimulatedApprovalAuthority,
    ) -> None:
        self.engine = engine
        self.client = client
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.policy_id = policy_id
        self.metrics = metrics
        self.inventory = inventory
        self.authority = authority

    def headers(
        self,
        actor: UUID,
        grants: set[str],
        *,
        key: str | None = None,
        version: str | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        if version is not None:
            result["If-Match"] = f'"{version}"'
        return result

    def count_audit(self, event_type: str) -> int:
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM governance.audit_event "
                        "WHERE environment_id=:environment AND event_type=:event"
                    ),
                    {"environment": str(self.environment_id), "event": event_type},
                ).scalar_one()
            )

    def table_count(self, table: str) -> int:
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    text(
                        f"SELECT count(*) FROM operations.{table} "
                        "WHERE environment_id=:environment"
                    ),
                    {"environment": str(self.environment_id)},
                ).scalar_one()
            )

    def expire(self, approval_id: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE operations.approval_application "
                    "SET valid_until=:expires WHERE approval_id=:approval"
                ),
                {
                    "expires": datetime.now(UTC) - timedelta(minutes=1),
                    "approval": approval_id,
                },
            )


def build_environment() -> OperationsEnvironment:
    import os

    url = os.environ["SENLY_OPERATIONS_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    store.ensure_schema(engine)
    environment_id = uuid4()
    organization_id = uuid4()
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-OPERATIONS-policy",
        valid_from=datetime.now(UTC) - timedelta(days=1),
        valid_until=datetime.now(UTC) + timedelta(days=1),
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    names = {
        EMPLOYEE: "SIMULATED员工",
        MANAGER: "SIMULATED管理",
        OTHER: "SIMULATED其他",
    }
    metrics = SimulatedMetricSource()
    inventory = SimulatedInventorySource()
    authority = SimulatedApprovalAuthority()

    def authorize(
        request: Request,
        resource: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del credentials
        actor = UUID(request.headers["X-Test-Actor"])
        grants = set(request.headers.get("X-Test-Grants", "").split(","))
        if action not in grants:
            raise OperationsFailure(403, "OPERATIONS_SCOPE_DENIED", "当前主体没有该动作授权")
        now = datetime.now(UTC)
        identity = AuthenticatedIdentity(
            principal_id=actor,
            issuer="urn:senly:simulated",
            subject=str(actor),
            client_id="simulated-web",
            transport="SESSION",
            issued_at=now,
            expires_at=now + timedelta(hours=1),
            token_id=None,
            session_digest=None,
        )
        context = TrustedExecutionContext(
            environment_id=environment_id,
            organization_id=organization_id,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-OPERATIONS",
            initiator_id=actor,
            executor_id=actor,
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
        return identity, context

    def simulate_metric_explain(
        context: TrustedExecutionContext, report_context: dict[str, Any]
    ) -> dict[str, Any]:
        del context
        return {
            "summary": (
                f"SIMULATED 指标解读：{report_context['metric_name']}"
                f"（{report_context['metric_version']}）当前值 {report_context['value']}"
                f"{report_context['unit']}"
            ),
            "drivers": ["天河区域门店客单稳步回升", "禅城店退款波动需核查"],
            "recommended_actions": ["对佛山禅城祖庙店发起库存与退款核对事项"],
            "model_version": "simulated-cp01-explainer",
            "model_call_id": "call-sim-metric-001",
            "provider_request_id": "req-sim-metric-001",
        }

    install_operations(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        metric_source=metrics,
        inventory_source=inventory,
        approval_authority=authority,
        authorize=authorize,
        display_name=lambda identity: names.get(identity.principal_id, str(identity.principal_id)),
        principal_name=names.get,
        metric_explainer=simulate_metric_explain,
        ensure_tables=True,
    )
    client = TestClient(app, base_url="https://localhost")
    return OperationsEnvironment(
        engine,
        client,
        environment_id,
        organization_id,
        policy.retention_policy_id,
        metrics,
        inventory,
        authority,
    )


def metric_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "metric_codes": ["net_sales", "orders", "average_order_value", "gross_margin"],
        "scope_label": "广东运营中心",
        "store_ids": [
            str(STORE_A),
            str(STORE_B),
            str(STORE_C),
            str(STORE_D),
        ],
        "from_date": "2026-11-01",
        "to_date": "2026-11-07",
    }
    document.update(changes)
    return document


def issue_payload(query_id: str, **changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "query_id": query_id,
        "name": "天河区域销售波动核查",
        "evidence_ref": "REPORT-1107-0842",
        "hypothesis": "客流下降与活动周期影响，跨日退款与缺货分别核查",
        "owner_id": str(MANAGER),
        "owner_name": "SIMULATED管理",
        "due_date": "2026-12-08",
        "metric_code": "net_sales",
        "metric_version": "v1.6",
        "priority": "高",
        "scope": "广东运营中心 / 2026-11-01 至 2026-11-07",
        "verification_materials": ["销售结算", "退款完成时点", "库存缺货快照"],
    }
    document.update(changes)
    return document


def recommendation_patch(quantity: str = "56", **changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "quantity": quantity,
        "reason": "按门店补货需求确认",
        "intent": "confirm",
    }
    document.update(changes)
    return document


def approval_payload(recommendation_id: str, version: str, **changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "recommendation_id": recommendation_id,
        "recommendation_version": version,
        "approver_id": str(MANAGER),
        "approver_name": "SIMULATED管理",
        "valid_until": "2026-12-08T10:00:00Z",
        "original_flow": "ERP 门店补货审批",
        "reason": "补足安全库存，保障门店可用库存",
    }
    document.update(changes)
    return document
