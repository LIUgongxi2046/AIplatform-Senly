from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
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

SCHEMA = "semantics"

metadata = MetaData(schema=SCHEMA)

METRIC_STATUSES = ("Draft", "Published", "Disabled")
MAPPING_STATUSES = ("PendingVerification", "Verified", "Published")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


metric_definition = Table(
    "metric_definition",
    metadata,
    *scope_columns(),
    Column("metric_id", String(64), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("name", String(200), nullable=False),
    Column("identifier", String(64), nullable=False),
    Column("formula", Text, nullable=False),
    Column("dimensions", Text, nullable=False),
    Column("unit", String(64), nullable=False),
    Column("currency", String(16), nullable=False),
    Column("time_boundary", Text, nullable=False),
    Column("timezone", String(64), nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("source_ref", String(200), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("calculation_scope", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default="Draft"),
    Column("definition", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    CheckConstraint("version>0", name="metric_version_positive"),
    status_check("status", METRIC_STATUSES, "metric_status"),
    UniqueConstraint("environment_id", "organization_id", "metric_id", name="metric_identity"),
)

object_mapping = Table(
    "object_mapping",
    metadata,
    *scope_columns(),
    Column("mapping_id", String(64), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("name", String(200), nullable=False),
    Column("identifier", String(64), nullable=False),
    Column("source_id", String(200), nullable=False),
    Column("unified_id", String(200), nullable=False),
    Column("unit_rule", String(64), nullable=False),
    Column("constraint_text", Text, nullable=False),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("valid_until", DateTime(timezone=True)),
    Column("source_ref", String(200), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("status", String(32), nullable=False, server_default="PendingVerification"),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("definition", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    CheckConstraint("version>0", name="mapping_version_positive"),
    status_check("status", MAPPING_STATUSES, "mapping_status"),
    UniqueConstraint("environment_id", "organization_id", "mapping_id", name="mapping_identity"),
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
        name="semantics_command_idempotency",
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
