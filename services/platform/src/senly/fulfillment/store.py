from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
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

SCHEMA = "fulfillment"

metadata = MetaData(schema=SCHEMA)


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def identity_columns(key: str) -> tuple[Column[Any], ...]:
    return (
        *scope_columns(),
        Column(key, String(36), nullable=False),
        Column("version", BigInteger, nullable=False, server_default="1"),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("created_by", String(36), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )


source_request = Table(
    "source_request",
    metadata,
    *identity_columns("request_id"),
    Column("request_number", String(40), nullable=False),
    Column("case_id", String(36), nullable=False),
    Column("case_number", String(32), nullable=False),
    Column("approval_id", String(36), nullable=False),
    Column("approval_number", String(40), nullable=False),
    Column("approval_parameter_digest", String(64), nullable=False),
    Column("idempotency_key", String(128), nullable=False),
    Column("parameter_digest", String(64), nullable=False),
    Column("sku", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("store_id", String(36), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("quantity", Numeric(14, 2), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("unit_price", Numeric(14, 4), nullable=False),
    Column("amount", Numeric(16, 2), nullable=False),
    Column("approver_id", String(36), nullable=False),
    Column("approver_name", String(200), nullable=False),
    Column("approval_valid_until", DateTime(timezone=True), nullable=False),
    Column("approval_decided_at", DateTime(timezone=True), nullable=False),
    Column("state", String(24), nullable=False),
    Column("attempt_count", Integer, nullable=False, server_default="0"),
    Column("run_ref", String(64)),
    Column("submitted_at", DateTime(timezone=True)),
    Column("last_error_code", String(64)),
    Column("last_error_message", Text),
    Column("source_version", String(64), nullable=False),
    Column("approval_status", String(24), nullable=False),
    Column("current_stock", Numeric(14, 2), nullable=False),
    Column("stock_unit", String(16), nullable=False),
    Column("stock_as_of", DateTime(timezone=True), nullable=False),
    Column("checks", JSONB, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "request_number",
        name="source_request_number",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "idempotency_key",
        name="source_request_idempotency",
    ),
    Index("source_request_scope", "environment_id", "organization_id", "state"),
)

source_document = Table(
    "source_document",
    metadata,
    *identity_columns("document_id"),
    Column("request_id", String(36), nullable=False),
    Column("document_number", String(64), nullable=False),
    Column("source_system", String(64), nullable=False),
    Column("source_event_id", String(64), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("state", String(32), nullable=False),
    Column("issued_at", DateTime(timezone=True), nullable=False),
    Column("payload", JSONB, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "document_number",
        name="source_document_number",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "request_id",
        name="source_document_request",
    ),
)

execution_event = Table(
    "execution_event",
    metadata,
    *scope_columns(),
    Column("event_id", String(36), nullable=False, primary_key=True),
    Column("request_id", String(36), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("kind", String(48), nullable=False),
    Column("title", String(200), nullable=False),
    Column("detail", Text, nullable=False),
    Column("state_label", String(32), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("actor_id", String(36), nullable=False),
    Column("source_event_id", String(64)),
    Column("source_version", String(64)),
    Column("applied", Boolean, nullable=False),
    Column("evidence_ref", String(200)),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "request_id",
        "sequence",
        name="execution_event_sequence",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "source_event_id",
        name="execution_event_source",
    ),
)

receipt_evidence = Table(
    "receipt_evidence",
    metadata,
    *scope_columns(),
    Column("evidence_id", String(36), nullable=False, primary_key=True),
    Column("request_id", String(36), nullable=False),
    Column("document_id", String(36)),
    Column("source_event_id", String(64), nullable=False),
    Column("request_number", String(40), nullable=False),
    Column("input_summary", Text, nullable=False),
    Column("output_summary", Text, nullable=False),
    Column("result_at", DateTime(timezone=True), nullable=False),
    Column("checks", JSONB, nullable=False),
    Column("passed_count", Integer, nullable=False),
    Column("total_count", Integer, nullable=False),
    Column("integrity_state", String(24), nullable=False),
    Column("evidence_ref", String(200), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "request_id",
        name="receipt_evidence_request",
    ),
)

fulfillment_record = Table(
    "fulfillment_record",
    metadata,
    *identity_columns("fulfillment_id"),
    Column("fulfillment_number", String(64), nullable=False),
    Column("request_id", String(36)),
    Column("document_id", String(36)),
    Column("document_number", String(64), nullable=False),
    Column("case_id", String(36)),
    Column("case_number", String(32)),
    Column("sku", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("store_id", String(36), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("warehouse", String(200), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("ordered_quantity", Numeric(14, 2), nullable=False),
    Column("shipped_quantity", Numeric(14, 2), nullable=False),
    Column("received_quantity", Numeric(14, 2), nullable=False),
    Column("status", String(24), nullable=False),
    Column("quality_state", String(24), nullable=False),
    Column("quality_note", Text),
    Column("expected_arrival", DateTime(timezone=True)),
    Column("source_version", BigInteger, nullable=False, server_default="0"),
    Column("source_system", String(64), nullable=False),
    Column("responsible_id", String(36), nullable=False),
    Column("responsible_name", String(200), nullable=False),
    Column("cancel_requested", Boolean, nullable=False, server_default="false"),
    Column("last_event_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "fulfillment_number",
        name="fulfillment_number",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "document_id",
        name="fulfillment_document",
    ),
    Index("fulfillment_scope", "environment_id", "organization_id", "status"),
)

fulfillment_event = Table(
    "fulfillment_event",
    metadata,
    *scope_columns(),
    Column("event_id", String(36), nullable=False, primary_key=True),
    Column("fulfillment_id", String(36), nullable=False),
    Column("source_event_id", String(64), nullable=False),
    Column("source_version", BigInteger, nullable=False),
    Column("kind", String(32), nullable=False),
    Column("shipped_quantity", Numeric(14, 2)),
    Column("received_quantity", Numeric(14, 2)),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("recorded_at", DateTime(timezone=True), server_default=text("statement_timestamp()")),
    Column("detail", Text, nullable=False),
    Column("applied", Boolean, nullable=False),
    Column("ignore_reason", Text),
    Column("payload", JSONB, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "source_event_id",
        name="fulfillment_event_source",
    ),
    Index("fulfillment_event_record", "environment_id", "organization_id", "fulfillment_id"),
)

difference_record = Table(
    "difference_record",
    metadata,
    *identity_columns("difference_id"),
    Column("fulfillment_id", String(36), nullable=False),
    Column("difference_number", String(48), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("quantity", Numeric(14, 2), nullable=False),
    Column("unit", String(16), nullable=False),
    Column("reason", Text, nullable=False),
    Column("status", String(24), nullable=False),
    Column("responsible_id", String(36), nullable=False),
    Column("responsible_name", String(200), nullable=False),
    Column("resolution", Text),
    Column("resolved_at", DateTime(timezone=True)),
    Column("source_flow", String(200), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "difference_number",
        name="difference_number",
    ),
    Index("difference_fulfillment", "environment_id", "organization_id", "fulfillment_id"),
)

completion_review = Table(
    "completion_review",
    metadata,
    *scope_columns(),
    Column("review_id", String(36), nullable=False, primary_key=True),
    Column("fulfillment_id", String(36), nullable=False),
    Column("reason", Text, nullable=False),
    Column("pending_items", JSONB, nullable=False),
    Column("actor_id", String(36), nullable=False),
    Column("actor_name", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("completion_review_record", "environment_id", "organization_id", "fulfillment_id"),
)

business_acceptance = Table(
    "business_acceptance",
    metadata,
    *scope_columns(),
    Column("acceptance_id", String(36), nullable=False, primary_key=True),
    Column("run_ref", String(64), nullable=False),
    Column("request_id", String(36)),
    Column("decision", String(16), nullable=False),
    Column("reason", Text, nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("confirmed_by", String(36), nullable=False),
    Column("confirmed_name", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("business_acceptance_run", "environment_id", "organization_id", "run_ref"),
)

recovery_record = Table(
    "recovery_record",
    metadata,
    *scope_columns(),
    Column("record_id", String(36), nullable=False, primary_key=True),
    Column("subject_type", String(24), nullable=False),
    Column("subject_id", String(64), nullable=False),
    Column("reason", Text, nullable=False),
    Column("result", Text, nullable=False),
    Column("actor_id", String(36), nullable=False),
    Column("actor_name", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("recovery_subject", "environment_id", "organization_id", "subject_type", "subject_id"),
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


def decimal_text(value: Decimal | int | float | None) -> str:
    if value is None:
        raise ValueError("数量不能为空")
    number = Decimal(str(value))
    if number == number.to_integral_value():
        return str(number.quantize(Decimal(1)))
    return format(number.normalize(), "f")
