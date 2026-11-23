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

SCHEMA = "training"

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


course = Table(
    "course",
    metadata,
    *identity_columns("course_id"),
    Column("course_number", String(40), nullable=False),
    Column("title", String(200), nullable=False),
    Column("position", String(200), nullable=False),
    Column("chapter_count", Integer, nullable=False),
    Column("chapters", JSONB, nullable=False),
    Column("question_bank", JSONB, nullable=False),
    Column("pass_rule", JSONB, nullable=False),
    Column("syllabus_version", String(64), nullable=False),
    Column("status", String(16), nullable=False),
    Column("published_by", String(36), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "course_number",
        name="course_number",
    ),
    Index("course_scope", "environment_id", "organization_id", "position", "status"),
)

enrollment = Table(
    "enrollment",
    metadata,
    *identity_columns("enrollment_id"),
    Column("course_id", String(36), nullable=False),
    Column("principal_id", String(36), nullable=False),
    Column("position", String(200), nullable=False),
    Column("progress", Integer, nullable=False),
    Column("state", String(16), nullable=False),
    Column("completed_chapters", JSONB, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "course_id",
        "principal_id",
        name="enrollment_course_principal",
    ),
    Index(
        "enrollment_principal",
        "environment_id",
        "organization_id",
        "principal_id",
        "state",
    ),
)

attempt = Table(
    "attempt",
    metadata,
    *identity_columns("attempt_id"),
    Column("attempt_number", String(40), nullable=False),
    Column("enrollment_id", String(36), nullable=False),
    Column("course_id", String(36), nullable=False),
    Column("principal_id", String(36), nullable=False),
    Column("question_bank_version", String(64), nullable=False),
    Column("answers", JSONB, nullable=False),
    Column("score", Integer, nullable=False),
    Column("score_state", String(16), nullable=False),
    Column("state", String(16), nullable=False),
    Column("score_basis", JSONB, nullable=False),
    Column("retraining_requirement", Text),
    Column("pass_score", Integer, nullable=False),
    Column("passed", String(8), nullable=False),
    Column("idempotency_key", String(128), nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=False),
    Column("scored_at", DateTime(timezone=True)),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "attempt_number",
        name="attempt_number",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "course_id",
        "principal_id",
        "idempotency_key",
        name="attempt_idempotency",
    ),
    Index(
        "attempt_principal",
        "environment_id",
        "organization_id",
        "principal_id",
        "state",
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
