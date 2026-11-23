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

SCHEMA = "ontology"

metadata = MetaData(schema=SCHEMA)

OBJECT_STATUSES = ("Draft", "Validating", "Ready", "Published", "Disabled", "Failed")
OBJECT_KINDS = ("OBJECT_TYPE", "RELATION_TYPE", "METRIC", "IDENTITY_MAPPING")
RULE_KINDS = ("COMPUTATION_RULE", "ACTION")
VALIDATION_STATES = ("NOT_RUN", "PASSED", "FAILED")
RELATION_STATUSES = ("Active", "Expired", "Disabled")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


object_definition = Table(
    "object_definition",
    metadata,
    *scope_columns(),
    Column("object_id", String(64), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("name", String(200), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("identifier", String(64), nullable=False),
    Column("fields_text", Text, nullable=False),
    Column("relation_endpoint", Text, nullable=False),
    Column("cardinality", Text, nullable=False),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("valid_until", DateTime(timezone=True)),
    Column("source_mapping", Text, nullable=False),
    Column("permission", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default="Draft"),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("definition", JSONB, nullable=False),
    Column("validation_state", String(16), nullable=False, server_default="NOT_RUN"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    CheckConstraint("version>0", name="object_version_positive"),
    status_check("status", OBJECT_STATUSES, "object_status"),
    status_check("kind", OBJECT_KINDS, "object_kind"),
    status_check("validation_state", VALIDATION_STATES, "object_validation_state"),
    UniqueConstraint("environment_id", "organization_id", "object_id", name="object_identity"),
)

rule_definition = Table(
    "rule_definition",
    metadata,
    *scope_columns(),
    Column("rule_id", String(64), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("name", String(2000), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("inputs_text", Text, nullable=False),
    Column("outputs_text", Text, nullable=False),
    Column("unit", String(64), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("approval", Text, nullable=False),
    Column("tool", Text, nullable=False),
    Column("unique_key", String(128), nullable=False),
    Column("completion_state", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default="Draft"),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("definition", JSONB, nullable=False),
    Column("validation_state", String(16), nullable=False, server_default="NOT_RUN"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    CheckConstraint("version>0", name="rule_version_positive"),
    status_check("status", OBJECT_STATUSES, "rule_status"),
    status_check("kind", RULE_KINDS, "rule_kind"),
    status_check("validation_state", VALIDATION_STATES, "rule_validation_state"),
    UniqueConstraint("environment_id", "organization_id", "rule_id", name="rule_identity"),
)

object_relation = Table(
    "object_relation",
    metadata,
    *scope_columns(),
    Column("relation_id", String(64), nullable=False),
    Column("subject_id", String(128), nullable=False),
    Column("object_id", String(128), nullable=False),
    Column("relation_label", String(64), nullable=False),
    Column("cardinality", String(32), nullable=False),
    Column("constraint_text", String(500), nullable=False),
    Column("source_batch", String(64), nullable=False),
    Column("status", String(32), nullable=False, server_default="Active"),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("valid_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    status_check("status", RELATION_STATUSES, "relation_status"),
    UniqueConstraint("environment_id", "organization_id", "relation_id", name="relation_identity"),
)

consumer = Table(
    "consumer",
    metadata,
    *scope_columns(),
    Column("consumer_id", String(64), nullable=False),
    Column("resource_id", String(64), nullable=False),
    Column("name", String(200), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("revision", String(64), nullable=False),
    Column("impact", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("environment_id", "organization_id", "consumer_id", name="consumer_identity"),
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
    Column("request_basis", JSONB(none_as_null=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "operation",
        "idempotency_key",
        name="ontology_command_idempotency",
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
