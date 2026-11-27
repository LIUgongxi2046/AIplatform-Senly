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

SCHEMA = "followup"

metadata = MetaData(schema=SCHEMA)

TASK_STATUSES = (
    "PendingReview",
    "PendingContact",
    "ContactedPendingResult",
    "UnreachableReschedule",
    "Completed",
    "Stopped",
    "ConsentRevoked",
)


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


task = Table(
    "task",
    metadata,
    *scope_columns(),
    Column("followup_id", String(64), nullable=False),
    Column("followup_number", String(64), nullable=False),
    Column("patient_name", String(200), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("purpose", String(200), nullable=False),
    Column("consent_scope", String(200), nullable=False),
    Column("consent_active", Boolean, nullable=False, server_default="true"),
    Column("assignee_id", String(36), nullable=False),
    Column("assignee_name", String(200), nullable=False),
    Column("source_doc_ref", String(200), nullable=False),
    Column("facts_summary", Text, nullable=False),
    Column("pending_checks", JSONB, nullable=False),
    Column("model_run_id", String(36)),
    Column("model_call_id", String(36)),
    Column("draft_version", Integer, nullable=False, server_default="1"),
    Column("channel", String(32)),
    Column("review_decision", String(32)),
    Column("review_basis", Text),
    Column("reviewed_by", String(200)),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("approved_draft_version", Integer),
    Column("outreach_request_id", String(64)),
    Column("channel_receipt_state", String(24)),
    Column("service_outcome", String(32)),
    Column("case_id", String(64)),
    Column("status", String(32), nullable=False, server_default="PendingReview"),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", TASK_STATUSES, "followup_task_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "followup_id", name="followup_task_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "followup_number", name="followup_task_number"
    ),
    Index("followup_task_scope", "environment_id", "organization_id", "status"),
)

event = Table(
    "event",
    metadata,
    *scope_columns(),
    Column("event_id", String(64), nullable=False),
    Column("followup_id", String(64), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("kind", String(32), nullable=False),
    Column("title", String(200), nullable=False),
    Column("detail", Text, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("actor_id", String(36), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "followup_id",
        "sequence",
        name="followup_event_sequence",
    ),
    Index("followup_event_task", "environment_id", "organization_id", "followup_id"),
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
        name="followup_command_idempotency",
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
