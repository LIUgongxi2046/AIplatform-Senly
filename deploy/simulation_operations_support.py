from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from senly.identity.models import TrustedExecutionContext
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
from sqlalchemy import text
from sqlalchemy.engine import Engine

from deploy.demo_seed.common import det_uuid, set_rls

EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")

STORE_A = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
STORE_B = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
STORE_C = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
STORE_D = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")

AS_OF = datetime(2026, 11, 7, 10, 25, tzinfo=UTC)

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

    def load_demo_inventory(self, engine: Engine, environment: UUID, organization: UUID) -> None:
        with engine.begin() as connection:
            set_rls(connection, environment, organization)
            rows = connection.execute(text("""
                SELECT * FROM operations.inventory_exception
                WHERE environment_id=:env AND organization_id=:org AND source='ERP-WMS'
            """), {"env": str(environment), "org": str(organization)}).mappings()
            for row in rows:
                number = row["case_number"].removeprefix("INV-")
                if not number.isdecimal():
                    continue
                if UUID(row["case_id"]) == det_uuid(organization, "demo-ops-case", int(number)):
                    fields = {key: row[key] for key in InventoryFact.model_fields}
                    fact = InventoryFact.model_validate(fields)
                    self.facts[fact.case_id] = fact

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
