from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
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

SCHEMA = "operations"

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


metric_definition = Table(
    "metric_definition",
    metadata,
    *identity_columns("definition_id"),
    Column("metric_code", String(64), nullable=False),
    Column("name", String(128), nullable=False),
    Column("unit", String(32), nullable=False),
    Column("formula", Text, nullable=False),
    Column("dimensions", JSONB, nullable=False),
    Column("metric_version", String(32), nullable=False),
    Column("source", String(200), nullable=False),
    Column("precision", Integer, nullable=False),
    Column("quality_state", String(24), nullable=False),
    Column("mapping_version", String(32), nullable=False),
    Column("missing_reason", Text),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "metric_code",
        "metric_version",
        name="metric_definition_version",
    ),
)

metric_query = Table(
    "metric_query",
    metadata,
    *identity_columns("query_id"),
    Column("scope_label", String(200), nullable=False),
    Column("store_ids", JSONB, nullable=False),
    Column("period_from", Date, nullable=False),
    Column("period_to", Date, nullable=False),
    Column("data_as_of", DateTime(timezone=True), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("metric_version", String(32), nullable=False),
    Column("mapping_version", String(32), nullable=False),
    Column("quality_state", String(24), nullable=False),
    Column("missing_reason", Text),
    Column("conclusion_allowed", Boolean, nullable=False),
    Column("metrics", JSONB, nullable=False),
    Column("ranking", JSONB, nullable=False),
    Column("trend", JSONB, nullable=False),
)

analysis_issue = Table(
    "analysis_issue",
    metadata,
    *identity_columns("issue_id"),
    Column("issue_number", String(32), nullable=False),
    Column("query_id", String(36), nullable=False),
    Column("name", String(200), nullable=False),
    Column("evidence_ref", String(200), nullable=False),
    Column("hypothesis", Text, nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("due_date", Date, nullable=False),
    Column("metric_code", String(64), nullable=False),
    Column("metric_version", String(32), nullable=False),
    Column("priority", String(8), nullable=False),
    Column("scope", String(500), nullable=False),
    Column("verification_materials", JSONB, nullable=False),
    Column("status", String(24), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "issue_number",
        name="analysis_issue_number",
    ),
)

inventory_exception = Table(
    "inventory_exception",
    metadata,
    *identity_columns("case_id"),
    Column("case_number", String(32), nullable=False),
    Column("sku", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("store_id", String(36), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("exception_type", String(32), nullable=False),
    Column("current_stock", Numeric(14, 2), nullable=False),
    Column("safety_stock", Numeric(14, 2), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("batch", String(64), nullable=False),
    Column("daily_sales", Numeric(14, 2), nullable=False),
    Column("unit_price", Numeric(14, 4), nullable=False),
    Column("data_as_of", DateTime(timezone=True), nullable=False),
    Column("source", String(64), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("rule_version", String(32), nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("status", String(32), nullable=False),
    Column("synced_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "case_number",
        name="inventory_exception_number",
    ),
)

inventory_recommendation = Table(
    "inventory_recommendation",
    metadata,
    *identity_columns("recommendation_id"),
    Column("case_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("quantity", Numeric(14, 2), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("basis", Text, nullable=False),
    Column("rule_version", String(32), nullable=False),
    Column("snapshot_version", String(64), nullable=False),
    Column("source_as_of", DateTime(timezone=True), nullable=False),
    Column("valid_until", DateTime(timezone=True), nullable=False),
    Column("status", String(24), nullable=False),
    Column("modification_reason", Text, nullable=False),
    Column("confirmed_by", String(36)),
    Column("confirmed_name", String(200)),
    Column("confirmed_at", DateTime(timezone=True)),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "recommendation_id",
        "revision",
        name="inventory_recommendation_revision",
    ),
)

approval_application = Table(
    "approval_application",
    metadata,
    *identity_columns("approval_id"),
    Column("case_id", String(36), nullable=False),
    Column("recommendation_id", String(36), nullable=False),
    Column("recommendation_revision", BigInteger, nullable=False),
    Column("approval_number", String(32), nullable=False),
    Column("quantity", Numeric(14, 2), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("unit_price", Numeric(14, 4), nullable=False),
    Column("amount", Numeric(14, 2), nullable=False),
    Column("applicant_id", String(36), nullable=False),
    Column("applicant_name", String(200), nullable=False),
    Column("approver_id", String(36), nullable=False),
    Column("approver_name", String(200), nullable=False),
    Column("title", String(200), nullable=True),
    Column("original_flow", String(200), nullable=False),
    Column("reason", Text, nullable=False),
    Column("valid_until", DateTime(timezone=True), nullable=False),
    Column("parameter_digest", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("decision", String(24)),
    Column("decision_reason", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("decided_by", String(36)),
    Column("decided_name", String(200)),
    Column("authority_ref", String(64)),
    Column("external_ref", String(64), nullable=False),
    Column("resource_check", Text, nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "approval_number",
        name="approval_application_number",
    ),
)

command = Table(
    "command",
    metadata,
    Column("environment_id", String(36), nullable=False),
    Column("organization_id", String(36), nullable=False),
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
        name="command_idempotency",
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
