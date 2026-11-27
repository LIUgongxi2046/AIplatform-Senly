from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class PlanStatus(StrEnum):
    CALCULATED = "Calculated"
    CONFIRMED = "Confirmed"
    INFEASIBLE = "Infeasible"
    SUPERSEDED = "Superseded"
    ADOPTED = "Adopted"


PLAN_STATUS_LABELS = {
    PlanStatus.CALCULATED: "已测算待确认",
    PlanStatus.CONFIRMED: "已确认待采纳",
    PlanStatus.INFEASIBLE: "约束不可满足",
    PlanStatus.SUPERSEDED: "快照变更待重算",
    PlanStatus.ADOPTED: "已采纳进入审批",
}


class ReplenishmentFailureCode(StrEnum):
    UNAVAILABLE = "REPLENISHMENT_RESOURCE_UNAVAILABLE"
    DENIED = "REPLENISHMENT_SCOPE_DENIED"
    INVALID = "REPLENISHMENT_INPUT_INVALID"
    CONFLICT = "REPLENISHMENT_STATE_CONFLICT"
    INFEASIBLE = "REPLENISHMENT_INFEASIBLE"
    SNAPSHOT_CHANGED = "REPLENISHMENT_SNAPSHOT_CHANGED"
    FORECAST_INACTIVE = "FORECAST_SERVICE_INACTIVE"


class ForecastProfileView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str
    profile_code: str
    service_status: str
    reason: str
    updated_at: AwareDatetime


class PlanCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_number: str = Field(min_length=1, max_length=64, pattern="\\S")
    sku: str = Field(min_length=1, max_length=64, pattern="\\S")
    product_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    store_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    store_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    unit: str = Field(default="盒", min_length=1, max_length=32, pattern="\\S")
    unit_price_cny: Decimal = Field(gt=Decimal("0"))
    lead_time_days: int = Field(ge=1, le=60)
    daily_sales: Decimal = Field(ge=Decimal("0"))
    current_stock: int = Field(ge=0)
    in_transit_stock: int = Field(default=0, ge=0)
    safety_stock: int = Field(ge=0)
    pack_size: int = Field(default=1, ge=1)
    min_order_qty: int = Field(default=1, ge=1)
    budget_limit_cny: Decimal = Field(gt=Decimal("0"))
    baseline_version: str = Field(default="BL-2026Q4-V1", min_length=1, max_length=64)
    use_independent_forecast_service: bool = False
    use_model: bool = False


class PlanConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommended_qty: int = Field(ge=1)
    adjustment_reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    expected_snapshot_version: int = Field(ge=1)


class SnapshotRefreshInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_stock: int = Field(ge=0)
    in_transit_stock: int = Field(default=0, ge=0)
    lead_time_days: int | None = Field(default=None, ge=1, le=60)


class PlanAdoptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_snapshot_version: int = Field(ge=1)
    approval_id: UUID | None = None
    note: str = Field(default="采纳补货方案并提交原审批", min_length=1, max_length=1000)


class PlanView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    plan_code: str
    case_number: str
    sku: str
    product_name: str
    store_id: str
    store_name: str
    unit: str
    unit_price_cny: str
    lead_time_days: int
    daily_sales: str
    current_stock: int
    in_transit_stock: int
    safety_stock: int
    pack_size: int
    min_order_qty: int
    budget_limit_cny: str
    recommended_qty: int
    estimated_cost_cny: str
    constraint_feasible: bool
    constraint_message: str
    calculation_basis: str
    stock_snapshot_version: int
    baseline_version: str
    adjustment_reason: str | None
    status: str
    status_label: str
    adopted_approval_id: str | None
    adopted_fulfillment_id: str | None
    model_run_id: str | None
    model_call_id: str | None
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class PlanPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PlanView]
    next_cursor: str | None = None
    total: int
