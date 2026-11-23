from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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

SCHEMA = "opportunities"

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


service_request = Table(
    "service_request",
    metadata,
    *identity_columns("request_id"),
    Column("request_number", String(32), nullable=False),
    Column("title", String(200), nullable=False),
    Column("system", String(64), nullable=False),
    Column("scope", String(500), nullable=False),
    Column("goal", Text, nullable=False),
    Column("acceptance", Text, nullable=False),
    Column("due_date", Date, nullable=False),
    Column("department", String(200), nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("assignee_id", String(36)),
    Column("assignee_name", String(200)),
    Column("status", String(32), nullable=False),
    Column("attachments", JSONB, nullable=False),
    Column("criteria", JSONB, nullable=False),
    Column("timeline", JSONB, nullable=False),
    UniqueConstraint("environment_id", "organization_id", "request_number"),
)

service_request_revision = Table(
    "service_request_revision",
    metadata,
    Column("environment_id", String(36), nullable=False),
    Column("organization_id", String(36), nullable=False),
    Column("request_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("status", String(32), nullable=False),
    Column("goal", Text, nullable=False),
    Column("acceptance", Text, nullable=False),
    Column("attachments", JSONB, nullable=False),
    Column("criteria", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "request_id",
        "revision",
        name="service_request_revision_identity",
    ),
)

planning_scene = Table(
    "planning_scene",
    metadata,
    *identity_columns("scene_id"),
    Column("title", String(200), nullable=False),
    Column("domain", String(64), nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("system", String(200), nullable=False),
    Column("scope", String(500), nullable=False),
    Column("objective", Text, nullable=False),
    Column("status", String(32), nullable=False),
    Column("readiness_ref", String(36)),
    Column("readiness_revision", BigInteger),
    Column("value_record_ref", String(36)),
    Column("latest_score", Numeric(5, 2)),
    Column("evidence_refs", JSONB, nullable=False),
    Column("dependencies", JSONB, nullable=False),
    Column("criteria", JSONB, nullable=False),
    Column("budget", Numeric(14, 2)),
    Column("published_version", String(64), nullable=False),
    UniqueConstraint("environment_id", "organization_id", "title"),
)

scene_evidence = Table(
    "scene_evidence",
    metadata,
    *identity_columns("evidence_id"),
    Column("scene_id", String(36)),
    Column("title", String(200), nullable=False),
    Column("source", String(500), nullable=False),
    Column("published_on", Date),
    Column("checked_on", Date),
    Column("version_label", String(64), nullable=False),
    Column("industry_fact", Text, nullable=False),
    Column("limits", Text, nullable=False),
    Column("business_step", String(500), nullable=False),
    Column("locator", String(1000), nullable=False),
    Column("state", String(16), nullable=False),
    Column("note", Text, nullable=False),
)

scene_score = Table(
    "scene_score",
    metadata,
    *identity_columns("score_id"),
    Column("scene_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("value_points", Integer),
    Column("data_points", Integer),
    Column("frequency_points", Integer),
    Column("delivery_points", Integer),
    Column("weighted_score", Numeric(5, 2)),
    Column("score_state", String(16), nullable=False),
    Column("readiness_ref", String(36)),
    Column("value_record_ref", String(36)),
    Column("evidence_refs", JSONB, nullable=False),
    Column("reason", Text, nullable=False),
    Column("reviewer_id", String(36), nullable=False),
)

scene_roadmap = Table(
    "scene_roadmap",
    metadata,
    *identity_columns("roadmap_id"),
    Column("scene_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("near_term_goal", Text, nullable=False),
    Column("long_term_goal", Text, nullable=False),
    Column("priority", String(32), nullable=False),
    Column("dependencies", JSONB, nullable=False),
    Column("resources", JSONB, nullable=False),
    Column("acceptance_conditions", Text, nullable=False),
    Column("receiver_id", String(36), nullable=False),
    Column("receiver_name", String(200), nullable=False),
    Column("decision_version", String(64), nullable=False),
    Column("evidence_refs", JSONB, nullable=False),
    Column("reason", Text, nullable=False),
)

scene_review = Table(
    "scene_review",
    metadata,
    *identity_columns("review_id"),
    Column("scene_id", String(36), nullable=False),
    Column("decision", String(24), nullable=False),
    Column("scope", String(500), nullable=False),
    Column("readiness_ref", String(36)),
    Column("readiness_revision", BigInteger),
    Column("value_record_ref", String(36)),
    Column("evidence_refs", JSONB, nullable=False),
    Column("reason", Text, nullable=False),
)

scene_exit = Table(
    "scene_exit",
    metadata,
    *identity_columns("exit_id"),
    Column("scene_id", String(36), nullable=False),
    Column("status", String(24), nullable=False),
    Column("scope", String(500), nullable=False),
    Column("open_items", Text, nullable=False),
    Column("receiver_id", String(36), nullable=False),
    Column("receiver_name", String(200), nullable=False),
    Column("effective_at", DateTime(timezone=True), nullable=False),
    Column("readiness_ref", String(36)),
    Column("value_record_ref", String(36)),
    Column("evidence_refs", JSONB, nullable=False),
    Column("reason", Text, nullable=False),
    Column("handoff_refs", JSONB, nullable=False),
    Column("stop_result_ref", String(36)),
    Column("open_items_receipt_ref", String(36)),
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
