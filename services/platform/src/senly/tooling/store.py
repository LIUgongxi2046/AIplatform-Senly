from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Engine

SCHEMA = "tooling"

metadata = MetaData(schema=SCHEMA)


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def identity_columns(key: str) -> tuple[Column[Any], ...]:
    return (
        *scope_columns(),
        Column(key, String(64), nullable=False),
        Column("revision", BigInteger, nullable=False, server_default="1"),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("created_by", String(36), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )


tool = Table(
    "tool",
    metadata,
    *identity_columns("tool_id"),
    Column(
        "resource_id",
        PG_UUID(as_uuid=True),
        nullable=False,
        server_default=text("gen_random_uuid()"),
    ),
    Column("name", String(200), nullable=False),
    Column("category", String(64), nullable=False),
    Column("system_name", String(200), nullable=False),
    Column("protocol", String(16), nullable=False),
    Column("operation", String(256), nullable=False),
    Column("mode", String(16), nullable=False),
    Column("tool_version", String(32), nullable=False),
    Column("status", String(24), nullable=False),
    Column("scope", String(256), nullable=False),
    Column("resource_scope", String(256), nullable=False),
    Column("credential_ref", String(128), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("api_id", String(64)),
    Column("mcp_service_id", String(36)),
    Column("endpoint", String(500)),
    Column("input_schema", JSONB, nullable=False),
    Column("output_schema", JSONB, nullable=False),
    Column("policy", JSONB, nullable=False),
    Column("draft_schema", JSONB),
    Column("draft_owner", String(200)),
    Column("draft_saved_at", DateTime(timezone=True)),
    Column("policy_draft", JSONB),
    Column("policy_draft_owner", String(200)),
    Column("policy_draft_at", DateTime(timezone=True)),
    Column("verification_state", String(24), nullable=False),
    Column("verification_summary", JSONB),
    UniqueConstraint(
        "environment_id", "organization_id", "tool_id", name="tool_key"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "resource_id", name="tool_resource_identity"
    ),
)


tool_version = Table(
    "tool_version",
    metadata,
    *scope_columns(),
    Column("tool_id", String(64), nullable=False),
    Column("tool_version", String(32), nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False),
    Column("actor", String(200), nullable=False),
    Column("change_note", Text, nullable=False),
    Column("status", String(24), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "tool_id",
        "tool_version",
        name="tool_version_key",
    ),
)

api_registry = Table(
    "api_registry",
    metadata,
    *identity_columns("api_id"),
    Column(
        "resource_id",
        PG_UUID(as_uuid=True),
        nullable=False,
        server_default=text("gen_random_uuid()"),
    ),
    Column("name", String(200), nullable=False),
    Column("category", String(64), nullable=False),
    Column("direction", String(24), nullable=False),
    Column("project_name", String(200), nullable=False),
    Column("system_name", String(200), nullable=False),
    Column("method", String(8), nullable=False),
    Column("path", String(500), nullable=False),
    Column("operation_id", String(256), nullable=False),
    Column("api_version", String(32), nullable=False),
    Column("stage", String(32), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("scope", String(256), nullable=False),
    Column("description", Text, nullable=False),
    Column("api_environment", String(32), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "method", "path",
        name="api_registry_route",
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "resource_id", name="api_registry_resource_identity"
    ),
)

api_version = Table(
    "api_version",
    metadata,
    *scope_columns(),
    Column("api_id", String(64), nullable=False),
    Column("api_version", String(32), nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False),
    Column("actor", String(200), nullable=False),
    Column("change_note", Text, nullable=False),
    Column("status", String(32), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "api_id", "api_version",
        name="api_version_key",
    ),
)

mcp_service = Table(
    "mcp_service",
    metadata,
    *scope_columns(),
    Column("service_id", String(36), nullable=False),
    Column("name", String(200), nullable=False),
    Column("protocol_version", String(32), nullable=False),
    Column("transport", String(24), nullable=False),
    Column("endpoint", String(500), nullable=False),
    Column("command", String(500)),
    Column("credential_ref", String(128), nullable=False),
    Column("scope", String(64), nullable=False),
    Column("test_role", String(64), nullable=False),
    Column("supported_versions", JSONB, nullable=False),
    Column("status", String(24), nullable=False),
    Column("revision", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "service_id", name="mcp_service_key"
    ),
)

mcp_capability = Table(
    "mcp_capability",
    metadata,
    *scope_columns(),
    Column("service_id", String(36), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("name", String(256), nullable=False),
    Column("title", String(200), nullable=False),
    Column("description", Text, nullable=False),
    Column("schema", JSONB),
    Column("read_only", Boolean),
    Column("resource_uri", String(500)),
    Column("mime_type", String(128)),
    Column("arguments", JSONB),
    Column("content", Text),
    Column("discovered_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "service_id",
        "kind",
        "name",
        name="mcp_capability_key",
    ),
)

resource_document = Table(
    "resource_document",
    metadata,
    *scope_columns(),
    Column("uri", String(500), nullable=False),
    Column("title", String(200), nullable=False),
    Column("mime_type", String(128), nullable=False),
    Column("body", Text, nullable=False),
    Column("document_version", String(32), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "uri", name="resource_document_key"
    ),
)

prompt_template = Table(
    "prompt_template",
    metadata,
    *scope_columns(),
    Column("name", String(128), nullable=False),
    Column("title", String(200), nullable=False),
    Column("description", Text, nullable=False),
    Column("arguments", JSONB, nullable=False),
    Column("content", Text, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "name", name="prompt_template_key"
    ),
)

call_record = Table(
    "call_record",
    metadata,
    *scope_columns(),
    Column("call_id", String(36), nullable=False),
    Column("tool_id", String(64), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("decision", String(16), nullable=False),
    Column("decision_reason", Text, nullable=False),
    Column("outcome", String(24), nullable=False),
    Column("http_status", Integer),
    Column("parameter_fingerprint", String(64), nullable=False),
    Column("source_version", String(128)),
    Column("request_revision", Integer),
    Column("idempotency_key", String(160), nullable=False),
    Column("request", JSONB),
    Column("response", JSONB),
    Column("is_error", Boolean, nullable=False),
    Column("reused", Boolean, nullable=False),
    Column("confirmation_ref", String(80)),
    Column("verification_case", String(64)),
    Column("actor_id", String(36), nullable=False),
    Column("actor_name", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("executed_at", DateTime(timezone=True)),
    Column("duration_ms", Integer),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "tool_id",
        "idempotency_key",
        name="call_idempotency",
    ),
)

verification_run = Table(
    "verification_run",
    metadata,
    *scope_columns(),
    Column("run_id", String(36), nullable=False),
    Column("tool_id", String(64), nullable=False),
    Column("tool_version", String(32), nullable=False),
    Column("case_code", String(64), nullable=False),
    Column("scenario", String(200), nullable=False),
    Column("parameters", JSONB, nullable=False),
    Column("http_status", Integer),
    Column("response", JSONB),
    Column("check_result", Text, nullable=False),
    Column("conclusion", String(24), nullable=False),
    Column("call_id", String(36)),
    Column("executed_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "run_id",
        name="verification_run_key",
    ),
)

access_grant = Table(
    "access_grant",
    metadata,
    *scope_columns(),
    Column("grant_id", String(36), nullable=False),
    Column("api_id", String(64), nullable=False),
    Column("project_name", String(200), nullable=False),
    Column("consumer", String(200), nullable=False),
    Column("grant_environment", String(32), nullable=False),
    Column("scope", String(256), nullable=False),
    Column("rpm", Integer, nullable=False),
    Column("daily_budget", Numeric(12, 2), nullable=False),
    Column("expires_at", Date, nullable=False),
    Column("status", String(24), nullable=False),
    Column("applicant", String(200), nullable=False),
    Column("reviewer", String(200)),
    Column("credential_ref", String(128)),
    Column("reason", Text, nullable=False),
    Column("history", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "grant_id", name="access_grant_key"
    ),
)

command = Table(
    "command",
    metadata,
    *scope_columns(),
    Column("operation", String(64), nullable=False),
    Column("idempotency_key", String(160), nullable=False),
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
        name="command_idempotency",
    ),
)

store_metric = Table(
    "store_metric",
    metadata,
    *scope_columns(),
    Column("store_id", String(64), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("business_date", Date, nullable=False),
    Column("sales", Numeric(14, 2), nullable=False),
    Column("orders", Integer, nullable=False),
    Column("source_version", String(128), nullable=False),
    Column("watermark", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "store_id",
        "business_date",
        name="store_metric_key",
    ),
)

inventory_snapshot = Table(
    "inventory_snapshot",
    metadata,
    *scope_columns(),
    Column("store_id", String(64), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("product_id", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("unit", String(32), nullable=False),
    Column("batch", String(64), nullable=False),
    Column("available", Integer, nullable=False),
    Column("safety_stock", Integer, nullable=False),
    Column("source_snapshot", String(128), nullable=False),
    Column("request_revision", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "store_id",
        "product_id",
        "batch",
        name="inventory_snapshot_key",
    ),
)

replenishment_draft = Table(
    "replenishment_draft",
    metadata,
    *scope_columns(),
    Column("draft_id", String(36), nullable=False),
    Column("store_id", String(64), nullable=False),
    Column("store_name", String(200), nullable=False),
    Column("product_id", String(64), nullable=False),
    Column("product_name", String(200), nullable=False),
    Column("unit", String(32), nullable=False),
    Column("batch", String(64), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("source_snapshot", String(128), nullable=False),
    Column("request_revision", Integer, nullable=False),
    Column("idempotency_key", String(160), nullable=False),
    Column("parameter_fingerprint", String(64), nullable=False),
    Column("status", String(64), nullable=False),
    Column("approval_status", String(64), nullable=False),
    Column("business_status", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "idempotency_key",
        name="replenishment_draft_idempotency",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "draft_id",
        name="replenishment_draft_key",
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


def today() -> date:
    return datetime.now(UTC).date()
