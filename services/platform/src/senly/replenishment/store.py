from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

SCHEMA = "replenishment"

metadata = MetaData(schema=SCHEMA)

PLAN_STATUSES = ("Calculated", "Confirmed", "Infeasible", "Superseded", "Adopted")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


forecast_profile = Table(
    "forecast_profile",
    metadata,
    *scope_columns(),
    Column("profile_id", String(64), nullable=False),
    Column("profile_code", String(64), nullable=False),
    Column("service_status", String(16), nullable=False, server_default="INACTIVE"),
    Column("reason", Text, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("service_status IN ('INACTIVE')", name="forecast_profile_inactive"),
    UniqueConstraint(
        "environment_id", "organization_id", "profile_id", name="forecast_profile_identity"
    ),
)

plan = Table(
    "plan",
    metadata,
    *scope_columns(),
    Column("plan_id", String(64), nullable=False),
    Column("plan_code", String(64), nullable=False),
    Column("case_number", String(64), nullable=False),
    Column("sku", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("store_id", String(64), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("unit", String(32), nullable=False),
    Column("unit_price_cny", Numeric(12, 2), nullable=False),
    Column("lead_time_days", Integer, nullable=False),
    Column("daily_sales", Numeric(12, 2), nullable=False),
    Column("current_stock", Integer, nullable=False),
    Column("in_transit_stock", Integer, nullable=False),
    Column("safety_stock", Integer, nullable=False),
    Column("pack_size", Integer, nullable=False),
    Column("min_order_qty", Integer, nullable=False),
    Column("budget_limit_cny", Numeric(12, 2), nullable=False),
    Column("recommended_qty", Integer, nullable=False),
    Column("estimated_cost_cny", Numeric(12, 2), nullable=False),
    Column("constraint_feasible", Boolean, nullable=False),
    Column("constraint_message", Text, nullable=False),
    Column("calculation_basis", Text, nullable=False),
    Column("stock_snapshot_version", Integer, nullable=False, server_default="1"),
    Column("baseline_version", String(64), nullable=False),
    Column("adjustment_reason", Text),
    Column("status", String(24), nullable=False),
    Column("adopted_approval_id", String(64)),
    Column("adopted_fulfillment_id", String(64)),
    Column("model_run_id", String(64)),
    Column("model_call_id", String(64)),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", PLAN_STATUSES, "replenishment_plan_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "plan_id", name="replenishment_plan_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "plan_code", name="replenishment_plan_code"
    ),
    Index("replenishment_plan_scope", "environment_id", "organization_id", "status"),
)

command = Table(
    "command",
    metadata,
    *scope_columns(),
    Column("command_id", String(36), nullable=False),
    Column("operation", String(64), nullable=False),
    Column("idempotency_key", String(128), nullable=False),
    Column("parameter_hash", String(64), nullable=False),
    Column("resource_id", String(64), nullable=False),
    Column("result_version", BigInteger, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "operation",
        "idempotency_key",
        name="replenishment_command_idempotency",
    ),
)


def ensure_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    metadata.create_all(engine, checkfirst=True)


def utc(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def new_id() -> UUID:
    return uuid4()
