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
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

SCHEMA = "recall"

metadata = MetaData(schema=SCHEMA)

NOTICE_STATUSES = (
    "PendingScope",
    "ScopeConfirmed",
    "Assigned",
    "PartiallyDisposed",
    "Completed",
)
TASK_DISPOSAL_STATUSES = ("Pending", "Disposed")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


notice = Table(
    "notice",
    metadata,
    *scope_columns(),
    Column("recall_id", String(64), nullable=False),
    Column("recall_number", String(64), nullable=False),
    Column("notice_version", String(32), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("sku", String(64), nullable=False),
    Column("batch_number", String(64), nullable=False),
    Column("affected_store_count", Integer, nullable=False),
    Column("has_trace_gap", Boolean, nullable=False, server_default="false"),
    Column("trace_gap_detail", Text, nullable=False),
    Column("scope_confirmed", Boolean, nullable=False, server_default="false"),
    Column("scope_confirmed_by", String(200)),
    Column("scope_confirmed_at", DateTime(timezone=True)),
    Column("scope_confirm_basis", Text),
    Column("status", String(32), nullable=False, server_default="PendingScope"),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", NOTICE_STATUSES, "recall_notice_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "recall_id", name="recall_notice_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "recall_number", name="recall_notice_number"
    ),
    Index("recall_notice_scope", "environment_id", "organization_id", "status"),
)

store_task = Table(
    "store_task",
    metadata,
    *scope_columns(),
    Column("task_id", String(64), nullable=False),
    Column("recall_id", String(64), nullable=False),
    Column("store_id", String(64), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("assignee_id", String(36), nullable=False),
    Column("assignee_name", String(200), nullable=False),
    Column("target_qty", Integer, nullable=False),
    Column("disposed_qty", Integer, nullable=False, server_default="0"),
    Column("quarantined_qty", Integer, nullable=False, server_default="0"),
    Column("acceptance_status", String(32), nullable=False, server_default="Pending"),
    Column("disposal_status", String(32), nullable=False, server_default="Pending"),
    Column("source_disposal_ref", String(64)),
    Column("evidence_note", Text),
    Column("deadline_at", String(64), nullable=False),
    Column("requirement", Text, nullable=False),
    Column("case_id", String(64)),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    status_check("disposal_status", TASK_DISPOSAL_STATUSES, "recall_task_disposal_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "task_id", name="recall_store_task_identity"
    ),
    Index("recall_task_notice", "environment_id", "organization_id", "recall_id"),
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
        name="recall_command_idempotency",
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
