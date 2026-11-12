from decimal import Decimal, localcontext
from graphlib import TopologicalSorter
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator

from senly.contracts.metering_models import (
    MeteringNativeUsageEntry,
    MeteringUsageRole,
    MeteringUsageState,
)
from senly.metering.budget import Amount, BudgetBalance

type Nonempty = Annotated[str, Field(min_length=1, max_length=256)]


class BudgetDefinition(BudgetBalance):
    parent_scope_id: UUID | None
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    approval_ref: UUID

    @model_validator(mode="after")
    def validate_definition(self) -> Self:
        if self.valid_until <= self.valid_from or self.parent_scope_id == self.scope_id:
            raise ValueError("预算期限或父范围无效")
        if self.confirmed_amount != 0 or self.reserved_amount != 0:
            raise ValueError("新增预算的已结算金额与未结预占必须为零")
        return self


class HistoricalAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    organization_snapshot_ref: UUID
    initiator_id: UUID
    principal_kind: Literal["EMPLOYEE", "SERVICE"]
    membership_id: UUID | None
    position_id: UUID | None
    department_id: UUID | None
    responsible_employee_id: UUID | None
    cost_center_id: UUID | None
    source_ref: UUID
    source_version: Nonempty
    captured_at: AwareDatetime

    @model_validator(mode="after")
    def validate_service_ownership(self) -> Self:
        if self.principal_kind == "SERVICE" and any(
            value is None
            for value in (self.department_id, self.responsible_employee_id, self.cost_center_id)
        ):
            raise ValueError("服务身份需要责任部门、责任员工及成本中心")
        return self


class NativeMeasurement(MeteringNativeUsageEntry):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def validate_measurement(self) -> Self:
        if (self.state == MeteringUsageState.Known) != (self.quantity is not None):
            raise ValueError("原生数量与取得状态不一致")
        if self.state != MeteringUsageState.Known and self.reason is None:
            raise ValueError("未知或不适用的原生字段需要说明依据")
        parents = [item.root for item in self.included_in]
        if self.source_field in parents or len(parents) != len(set(parents)):
            raise ValueError("原生分类不能包含自身")
        if (self.accounting_role == MeteringUsageRole.SUBSET) != bool(parents):
            raise ValueError("原生分类与包含关系不一致")
        if self.state in {MeteringUsageState.Known, MeteringUsageState.NotApplicable} and (
            self.evidence_ref is None
        ):
            raise ValueError("已取得或不适用的原生字段需要来源依据")
        if self.state == MeteringUsageState.NotApplicable and (
            self.accounting_role != MeteringUsageRole.NOT_APPLICABLE or parents
        ):
            raise ValueError("不适用的原生字段不能参与包含关系")
        if self.state == MeteringUsageState.Known and (
            self.accounting_role == MeteringUsageRole.NOT_APPLICABLE
        ):
            raise ValueError("已取得的原生字段需要当前计量分类")
        return self


class PriceRate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_field: Nonempty
    native_unit: Annotated[str, Field(min_length=1, max_length=32)]
    unit_amount: Amount
    unit_quantity: Annotated[Decimal, Field(gt=0, max_digits=24, decimal_places=8)]


class PriceDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pricing_version: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    source_ref: UUID
    source_version: Nonempty
    usage_mapping_ref: UUID
    rates: tuple[PriceRate, ...] = Field(min_length=1)
    rounding: Literal["ROUND_HALF_EVEN", "ROUND_HALF_UP", "ROUND_CEILING"]

    @model_validator(mode="after")
    def validate_rates(self) -> Self:
        if len({rate.source_field for rate in self.rates}) != len(self.rates):
            raise ValueError("计价字段不能重复")
        return self

    def amount(self, measurements: tuple[NativeMeasurement, ...]) -> Decimal | None:
        indexed = {item.source_field: item for item in measurements}
        if len(indexed) != len(measurements):
            raise ValueError("原生计量字段不能重复")
        graph = {
            field: tuple(parent.root for parent in item.included_in)
            for field, item in indexed.items()
        }
        if any(parent not in indexed for parents in graph.values() for parent in parents):
            raise ValueError("原生分类引用未知合计字段")
        tuple(TopologicalSorter(graph).static_order())
        charged = {rate.source_field for rate in self.rates}
        with localcontext() as context:
            context.prec = 64
            total = Decimal(0)
            for rate in self.rates:
                measurement = indexed[rate.source_field]
                pending = list(graph[measurement.source_field])
                visited: set[str] = set()
                while pending:
                    parent = pending.pop()
                    if parent in charged:
                        raise ValueError("计价规则同时收费已包含分类和原合计")
                    if parent not in visited:
                        pending.extend(graph[parent])
                        visited.add(parent)
                if measurement.native_unit != rate.native_unit:
                    raise ValueError("原生计量单位与计价版本不一致")
                if measurement.quantity is None or (
                    measurement.accounting_role == MeteringUsageRole.UNKNOWN
                ):
                    return None
                total += Decimal(measurement.quantity) * rate.unit_amount / rate.unit_quantity
            return total.quantize(Decimal("0.00000001"), rounding=self.rounding)


class CallPreparation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: UUID
    run_id: UUID
    step_id: UUID
    invocation_key: Annotated[str, Field(min_length=1, max_length=128)]
    request_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    original_call_id: UUID | None
    executor_id: UUID
    model_id: UUID
    model_revision: Annotated[int, Field(gt=0)]
    model_version: Annotated[str, Field(min_length=1, max_length=200)]
    pricing_version: UUID
    trace_id: UUID
    span_id: UUID
    configuration: dict[str, JsonValue]
    native_unit: Annotated[str, Field(min_length=1, max_length=32)]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    reservation_amount: Amount


class UsageEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_key: Nonempty
    kind: Literal["USAGE", "BILL", "DECISION"]
    evidence_ref: UUID
    actor_id: UUID
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    provider_request_id: Annotated[str, Field(min_length=1, max_length=256)] | None
    send_state: Literal["Sent", "NotSent", "SendUnknown"]
    usage_state: Literal["Known", "Unknown", "Reconciled"]
    native_usage: tuple[NativeMeasurement, ...]
    input_units: Amount | None
    output_units: Amount | None
    actual_amount: Amount | None
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    raw_usage: dict[str, JsonValue]
    settlement_amount: Amount | None

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        if self.send_state == "Sent" and self.provider_request_id is None:
            raise ValueError("已发送调用需要原供应商请求编号")
        if self.usage_state == "Reconciled" and self.actual_amount is None:
            raise ValueError("完成费用核对需要实际金额")
        if self.send_state == "NotSent" and (
            self.actual_amount != 0 or self.usage_state != "Reconciled"
        ):
            raise ValueError("确定未发送的调用需要独立零费用核对依据")
        if self.kind == "DECISION":
            if self.actual_amount is not None or self.usage_state != "Unknown":
                raise ValueError("预算责任决定需要保留原生用量和实际费用未知")
        elif self.settlement_amount is not None:
            raise ValueError("预算责任金额只用于获准处理决定")
        return self
