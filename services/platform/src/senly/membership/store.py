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

SCHEMA = "membership"

metadata = MetaData(schema=SCHEMA)

CAMPAIGN_STATUSES = (
    "Draft",
    "PendingReview",
    "Approved",
    "Returned",
    "Deferred",
    "PartiallyFailed",
    "Completed",
)
OUTREACH_STATES = ("Submitted", "PartiallyFailed", "Unknown", "Completed")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


member_consent = Table(
    "member_consent",
    metadata,
    *scope_columns(),
    Column("member_id", String(64), nullable=False),
    Column("member_name", String(200), nullable=False),
    Column("region", String(64), nullable=False),
    Column("active_days", Integer, nullable=False),
    Column("channel_sms", Boolean, nullable=False, server_default="true"),
    Column("channel_wecom", Boolean, nullable=False, server_default="true"),
    Column("consent_active", Boolean, nullable=False, server_default="true"),
    Column("unsubscribed", Boolean, nullable=False, server_default="false"),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "member_id", name="member_consent_identity"
    ),
)

campaign = Table(
    "campaign",
    metadata,
    *scope_columns(),
    Column("campaign_id", String(64), nullable=False),
    Column("campaign_code", String(64), nullable=False),
    Column("title", String(200), nullable=False),
    Column("purpose", String(200), nullable=False),
    Column("crm_grant_ref", String(128), nullable=False),
    Column("segment_condition", Text, nullable=False),
    Column("target_region", String(64), nullable=False),
    Column("channel", String(32), nullable=False),
    Column("unsubscribe_rule", String(200), nullable=False),
    Column("scope_as_of", DateTime(timezone=True), nullable=False),
    Column("reachable_count", Integer, nullable=False),
    Column("excluded_count", Integer, nullable=False, server_default="0"),
    Column("planned_date", String(32), nullable=False),
    Column("content_version", String(32), nullable=False),
    Column("draft_content", Text, nullable=False),
    Column("reviewer_name", String(200)),
    Column("review_decision", String(32)),
    Column("review_basis", Text),
    Column("approved_content_version", String(32)),
    Column("status", String(32), nullable=False, server_default="PendingReview"),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", CAMPAIGN_STATUSES, "membership_campaign_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "campaign_id", name="membership_campaign_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "campaign_code", name="membership_campaign_code"
    ),
    Index("membership_campaign_scope", "environment_id", "organization_id", "status"),
)

outreach_request = Table(
    "outreach_request",
    metadata,
    *scope_columns(),
    Column("request_id", String(64), nullable=False),
    Column("campaign_id", String(64), nullable=False),
    Column("crm_application_number", String(64), nullable=False),
    Column("content_version", String(32), nullable=False),
    Column("channel", String(32), nullable=False),
    Column("intended_count", Integer, nullable=False),
    Column("sent_count", Integer, nullable=False),
    Column("excluded_count", Integer, nullable=False),
    Column("failed_count", Integer, nullable=False),
    Column("unknown_count", Integer, nullable=False),
    Column("state", String(32), nullable=False),
    Column("recipient_receipts", JSONB, nullable=False),
    Column("source_receipt", JSONB),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("state", OUTREACH_STATES, "membership_outreach_state"),
    UniqueConstraint(
        "environment_id", "organization_id", "request_id", name="membership_outreach_identity"
    ),
    Index("membership_outreach_campaign", "environment_id", "organization_id", "campaign_id"),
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
        name="membership_command_idempotency",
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
