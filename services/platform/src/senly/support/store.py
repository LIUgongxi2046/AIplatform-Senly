from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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

SCHEMA = "support"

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


ticket = Table(
    "ticket",
    metadata,
    *identity_columns("ticket_id"),
    Column("ticket_number", String(40), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("member_name", String(200), nullable=False),
    Column("assignee_id", String(36), nullable=False),
    Column("assignee_name", String(200), nullable=False),
    Column("order_id", String(64)),
    Column("order_number", String(64)),
    Column("channel", String(32), nullable=False),
    Column("status", String(24), nullable=False),
    Column("order_facts", JSONB, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "ticket_number",
        name="ticket_number",
    ),
    Index("ticket_scope", "environment_id", "organization_id", "status"),
)

ticket_event = Table(
    "ticket_event",
    metadata,
    *scope_columns(),
    Column("event_id", String(36), nullable=False, primary_key=True),
    Column("ticket_id", String(36), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("kind", String(32), nullable=False),
    Column("title", String(200), nullable=False),
    Column("detail", Text, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("actor_id", String(36), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "ticket_id",
        "sequence",
        name="ticket_event_sequence",
    ),
    Index("ticket_event_ticket", "environment_id", "organization_id", "ticket_id"),
)

reply = Table(
    "reply",
    metadata,
    *identity_columns("reply_id"),
    Column("reply_number", String(40), nullable=False),
    Column("ticket_id", String(36), nullable=False),
    Column("content", Text, nullable=False),
    Column("basis", Text, nullable=False),
    Column("facts", JSONB, nullable=False),
    Column("state", String(16), nullable=False),
    Column("decision", String(16)),
    Column("review_reason", Text),
    Column("channel_request_id", String(64)),
    Column("receipt", JSONB),
    Column("receipt_state", String(16)),
    Column("confirmed_by", String(36)),
    Column("confirmed_at", DateTime(timezone=True)),
    Column("sent_at", DateTime(timezone=True)),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "reply_number",
        name="reply_number",
    ),
    Index("reply_ticket", "environment_id", "organization_id", "ticket_id", "state"),
)

command = Table(
    "command",
    metadata,
    *scope_columns(),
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
