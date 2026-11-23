from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

SCHEMA = "adoption"

metadata = MetaData(schema=SCHEMA)


def identity_columns(key: str) -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
        Column(key, String(36), nullable=False),
        Column("version", BigInteger, nullable=False, server_default="1"),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("created_by", String(36), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


adoption_cohort = Table(
    "adoption_cohort",
    metadata,
    *identity_columns("cohort_id"),
    Column("name", String(4000), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("use_case_id", String(36)),
    Column("start_at", DateTime(timezone=True), nullable=False),
    Column("end_at", DateTime(timezone=True), nullable=False),
    Column("task_set_snapshot_ref", String(36), nullable=False),
    Column("eligibility_rule_version", String(36), nullable=False),
    Column("baseline_ref", String(36)),
    Column("comparison_ref", String(36)),
    Column("measurement_policy_ref", String(36), nullable=False),
    Column("verification_ref", String(36)),
    Column("business_confirmation_ref", String(36)),
)

adoption_task = Table(
    "adoption_task",
    metadata,
    *scope_columns(),
    Column("record_id", String(36), nullable=False),
    Column("task_cohort_id", String(36), nullable=False),
    Column("recorded_by", String(36), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("business_key", String(4000), nullable=False),
    Column("source_task_ref", String(4000), nullable=False),
    Column("run_id", String(36)),
    Column("eligible", Boolean, nullable=False),
    Column("entered_ai", Boolean, nullable=False),
    Column("adoption", String(16), nullable=False),
    Column("business_complete", Boolean, nullable=False),
    Column("quality_accepted", Boolean, nullable=False),
    Column("reason", String(4000), nullable=False),
    Column("evidence_refs", JSONB(), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("supersedes_record_id", String(36)),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "task_cohort_id",
        "business_key",
        name="adoption_task_business_key",
    ),
)

value_record = Table(
    "value_record",
    metadata,
    *identity_columns("value_record_id"),
    Column("task_cohort_id", String(36), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("start_at", DateTime(timezone=True), nullable=False),
    Column("end_at", DateTime(timezone=True), nullable=False),
    Column("measurement_policy_ref", String(36), nullable=False),
    Column("baseline_ref", String(36)),
    Column("comparison_ref", String(36)),
    Column("full_time_ref", String(36)),
    Column("cost_ref", String(36)),
    Column("cash_benefit_ref", String(36)),
    Column("released_hours_ref", String(36)),
    Column("working_capital_ref", String(36)),
    Column("incremental_revenue_ref", String(36)),
    Column("profit_contribution_ref", String(36)),
    Column("allocation_policy_ref", String(36), nullable=False),
    Column("attribution_limits", String(4000), nullable=False),
    Column("measurement_kind", String(16), nullable=False),
    Column("assumptions_ref", String(36)),
    Column("calculation_state", String(32), nullable=False),
    Column("calculation_result_ref", String(36)),
    Column("verification_ref", String(36)),
    Column("finance_decision_ref", String(36)),
    Column("confirmed_by", String(36)),
    Column("confirmed_at", DateTime(timezone=True)),
    Column("evidence_refs", JSONB(), nullable=False),
)

support_item = Table(
    "support_item",
    metadata,
    *identity_columns("support_item_id"),
    Column("category", String(24), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("run_id", String(36)),
    Column("device_id", String(36)),
    Column("task_cohort_id", String(36)),
    Column("evidence_permission_ref", String(36)),
    Column("contact_ref", String(36), nullable=False),
    Column("requester_id", String(36), nullable=False),
    Column("owner_id", String(36)),
    Column("state", String(32), nullable=False),
    Column("resolution_ref", String(36)),
    Column("asset_version_ref", String(36)),
    Column("support_effort_ref", String(36)),
    Column("notification_ref", String(36)),
    Column("verification_ref", String(36)),
    Column("confirmation_ref", String(36)),
    Column("confirmed_by", String(36)),
)

expansion_review = Table(
    "expansion_review",
    metadata,
    *identity_columns("expansion_review_id"),
    Column("scene_id", String(36)),
    Column("new_scope", String(500), nullable=False),
    Column("differences", Text, nullable=False),
    Column("tests_and_receivers", Text, nullable=False),
    Column("budget", String(64), nullable=False),
    Column("evidence_refs", JSONB(), nullable=False),
    Column("reason", Text, nullable=False),
    Column("decision", String(32), nullable=False),
    Column("confirmed", Boolean, nullable=False),
)

command = Table(
    "command",
    metadata,
    *scope_columns(),
    Column("command_id", String(36), nullable=False),
    Column("operation", String(64), nullable=False),
    Column("idempotency_key", String(128), nullable=False),
    Column("parameter_hash", String(64), nullable=False),
    Column("resource_id", String(36), nullable=False),
    Column("result_version", BigInteger, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "operation",
        "idempotency_key",
        name="adoption_command_idempotency",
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
