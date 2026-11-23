from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

SCHEMA = "context"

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


context_grant = Table(
    "context_grant",
    metadata,
    *identity_columns("context_grant_id"),
    Column("device_session_id", String(36), nullable=False),
    Column("principal_id", String(36), nullable=False),
    Column("types", JSONB, nullable=False),
    Column("targets", JSONB, nullable=False),
    Column("purpose", String(128), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("processing_region", String(64), nullable=False),
    Column("retention_policy_id", String(36), nullable=False),
    Column("state", String(16), nullable=False),
    Column("revocation_ref", String(36)),
    Column("capture_stopped_receipt_ref", String(36)),
    Column("revoke_reason", Text),
    Index(
        "context_grant_principal",
        "environment_id",
        "organization_id",
        "principal_id",
        "state",
    ),
    Index("context_grant_device", "environment_id", "organization_id", "device_session_id"),
)

data_processing_policy = Table(
    "data_processing_policy",
    metadata,
    *identity_columns("policy_id"),
    Column("processing_region", String(64), nullable=False),
    Column("provider", String(128), nullable=False),
    Column("task_retention", String(64), nullable=False),
    Column("audit_retention", String(64), nullable=False),
    Column("personal_memory", String(128), nullable=False),
    Column("export_permission", String(32), nullable=False),
    Column("effective_version", String(64), nullable=False),
    Column("frozen_retention", String(200), nullable=False),
    Column("export_record", String(200), nullable=False),
    Column("region_policy_version", String(64), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "effective_version",
        name="data_processing_policy_version",
    ),
)

data_processing_policy_current = Table(
    "data_processing_policy_current",
    MetaData(schema=SCHEMA),
    *scope_columns(),
    Column("policy_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False),
)

context_target = Table(
    "context_target",
    metadata,
    *identity_columns("target_id"),
    Column("target_name", String(200), nullable=False),
    Column("target_kind", String(16), nullable=False),
    Column("application", String(128), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "target_name",
        name="context_target_name",
    ),
)

terms_document = Table(
    "terms_document",
    metadata,
    *identity_columns("terms_id"),
    Column("title", String(200), nullable=False),
    Column("body", Text, nullable=False),
    Column("version_label", String(64), nullable=False),
    Column("effective_date", String(32), nullable=False),
)

voice_transcript = Table(
    "voice_transcript",
    metadata,
    *identity_columns("voice_session_id"),
    Column("principal_id", String(36), nullable=False),
    Column("transcript", Text, nullable=False),
    Column("target_name", String(200)),
    Column("key_fields", JSONB, nullable=False),
    Index(
        "voice_transcript_principal",
        "environment_id",
        "organization_id",
        "principal_id",
    ),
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
