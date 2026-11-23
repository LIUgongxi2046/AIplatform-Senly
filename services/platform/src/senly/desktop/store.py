from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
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

SCHEMA = "desktop"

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


desktop_session = Table(
    "desktop_session",
    metadata,
    *identity_columns("desktop_session_id"),
    Column("device_id", String(36), nullable=False),
    Column("principal_id", String(36), nullable=False),
    Column("os_session_id", String(200), nullable=False),
    Column("target_account_ref", String(36)),
    Column("scope_ref", String(36), nullable=False),
    Column("state", String(16), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True)),
    Column("run_ids", JSONB, nullable=False),
    Column("review_ref", String(36)),
    Column("retention_policy_id", String(36), nullable=False),
    Column("target_application_ref", String(36)),
    Column("outcome", String(16)),
    Column("review_state", String(16)),
    Column("draft_state", String(16)),
    Column("question_ref", Text),
    Column("guidance_timeline_ref", Text),
    Column("draft_snapshot_ref", Text),
    Column("revoke_reason", Text),
    Index(
        "desktop_session_principal",
        "environment_id",
        "organization_id",
        "principal_id",
        "state",
    ),
    Index("desktop_session_device", "environment_id", "organization_id", "device_id"),
)

assistant_settings = Table(
    "assistant_settings",
    metadata,
    *identity_columns("principal_id"),
    Column("shortcut_key", String(64), nullable=False),
    Column("tray_entry", Boolean, nullable=False),
    Column("floating_entry", Boolean, nullable=False),
    Column("voice_input", Boolean, nullable=False),
    Column("voice_output", Boolean, nullable=False),
    Column("default_authorization", Boolean, nullable=False),
    Column("quiet_period", String(64), nullable=False),
    Column("lock_screen_hide", Boolean, nullable=False),
    Column("auto_read", Boolean, nullable=False),
    Column("continuous_listening", Boolean, nullable=False),
    Column("reading_speed", String(16), nullable=False),
)

client_release = Table(
    "client_release",
    metadata,
    *identity_columns("release_id"),
    Column("platform", String(32), nullable=False),
    Column("client_version", String(64)),
    Column("architecture", String(64)),
    Column("state", String(16), nullable=False),
    Column("signer", String(200)),
    Column("checksum", String(64)),
    Column("install_doc_ref", Text),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "platform",
        name="client_release_platform",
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
