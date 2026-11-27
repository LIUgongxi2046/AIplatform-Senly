from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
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

SCHEMA = "acceptance"

metadata = MetaData(schema=SCHEMA)

ACCEPTANCE_STATES = (
    "Draft",
    "Running",
    "ReviewPending",
    "Passed",
    "Conditional",
    "Rejected",
    "Blocked",
)
ITEM_STATES = ("Passed", "Failed", "NOT_RUN", "PendingReview", "Blocked", "NOT_APPLICABLE")
INDEPENDENCE = ("Independent", "Assisted", "SharedAccount", "Unknown", "NOT_RUN")
HANDOVER_STATES = ("Draft", "Running", "ReviewPending", "Received", "Rejected", "Blocked")
SUPPORT_TERMS = ("FIXED_TERM", "ONGOING")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def state_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


acceptance = Table(
    "acceptance",
    metadata,
    *scope_columns(),
    Column("acceptance_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("scene_id", String(64), nullable=False),
    Column("scene_title", String(200), nullable=False),
    Column("name", String(200), nullable=False),
    Column("approved_scope", Text, nullable=False),
    Column("approved_scope_ref", String(36)),
    Column("owner_id", String(36), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("config_version", String(64), nullable=False),
    Column("fixed_count", Integer, nullable=False),
    Column("target_environment", String(32), nullable=False),
    Column("task_set_source", Text, nullable=False),
    Column("expected_conditions", Text, nullable=False),
    Column("review_decision", String(32)),
    Column("result_diff", Text),
    Column("evidence_ref", String(200)),
    Column("handling_basis", Text),
    Column("state", String(32), nullable=False, server_default="Draft"),
    Column("full_scope_received", Boolean, nullable=False, server_default="false"),
    Column("remaining_conditions", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("version>0", name="acceptance_version_positive"),
    CheckConstraint("fixed_count>=0", name="acceptance_fixed_count_nonnegative"),
    state_check("state", ACCEPTANCE_STATES, "acceptance_state"),
    UniqueConstraint(
        "environment_id", "organization_id", "acceptance_id", name="acceptance_identity"
    ),
)

verification_item = Table(
    "verification_item",
    metadata,
    *scope_columns(),
    Column("item_id", String(36), nullable=False),
    Column("acceptance_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("assertion", Text, nullable=False),
    Column("requested_result", String(32), nullable=False),
    Column("actual_result_ref", String(200)),
    Column("evidence_refs", JSONB, nullable=False),
    Column("notes", Text),
    Column("independence", String(32), nullable=False, server_default="NOT_RUN"),
    Column("recorded_by", String(36), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("version>0", name="item_version_positive"),
    state_check("requested_result", ITEM_STATES, "item_requested_result"),
    state_check("independence", INDEPENDENCE, "item_independence"),
    UniqueConstraint("environment_id", "organization_id", "item_id", name="item_identity"),
)

handover = Table(
    "handover",
    metadata,
    *scope_columns(),
    Column("handover_id", String(36), nullable=False),
    Column("acceptance_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("receiver_team", Text, nullable=False),
    Column("asset_package", Text, nullable=False),
    Column("independent_operations", Text, nullable=False),
    Column("support_term", String(32), nullable=False),
    Column("support_ends_at", DateTime(timezone=True)),
    Column("evidence_ref", String(200), nullable=False),
    Column("handling_basis", Text, nullable=False),
    Column("state", String(32), nullable=False, server_default="Draft"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("version>0", name="handover_version_positive"),
    state_check("state", HANDOVER_STATES, "handover_state"),
    state_check("support_term", SUPPORT_TERMS, "handover_support_term"),
    UniqueConstraint("environment_id", "organization_id", "handover_id", name="handover_identity"),
)

command = Table(
    "command",
    metadata,
    *scope_columns(),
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
        name="acceptance_command_idempotency",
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
