from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

SCHEMA = "readiness"

metadata = MetaData(schema=SCHEMA)


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def new_id() -> UUID:
    return uuid4()


use_case = Table(
    "use_case",
    metadata,
    *scope_columns(),
    Column("use_case_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("opportunity_id", String(36), nullable=False),
    Column("scene_code", String(64), nullable=True),
    Column("title", String(200), nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("status", String(32), nullable=False, server_default="PendingDiagnosis"),
    Column("definition", JSONB, nullable=False),
    Column("readiness_ref", String(36), nullable=True),
    Column("decision_ref", String(36), nullable=True),
    Column("exit_request_ref", String(36), nullable=True),
    CheckConstraint("version > 0", name="use_case_version_positive"),
    UniqueConstraint(
        "environment_id", "organization_id", "use_case_id", name="readiness_use_case_identity"
    ),
)

readiness_record = Table(
    "readiness_record",
    metadata,
    *scope_columns(),
    Column("readiness_id", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("use_case_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("owner_id", String(36), nullable=False),
    Column("scope_ref", String(36), nullable=False),
    Column("evidence_ref", String(36), nullable=False),
    Column("checks", JSONB, nullable=False),
    Column("decision", String(32), nullable=False, server_default="PENDING_EVIDENCE"),
    Column("decision_ref", String(36), nullable=True),
    Column("effective", Boolean, nullable=False, server_default="false"),
    Column("valid_until", DateTime(timezone=True), nullable=True),
    Column("scope_version_label", String(200), nullable=True),
    Column("reason", Text, nullable=True),
    Column("exit_request_ref", String(36), nullable=True),
    CheckConstraint("version > 0", name="readiness_record_version_positive"),
    CheckConstraint("revision > 0", name="readiness_record_revision_positive"),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "readiness_id",
        name="readiness_record_identity",
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "use_case_id",
        "revision",
        name="readiness_record_use_case_revision",
    ),
)

resource_decision = Table(
    "resource_decision",
    metadata,
    *scope_columns(),
    Column("decision_id", String(36), nullable=False),
    Column("use_case_id", String(36), nullable=False),
    Column("affected_use_case_ids", JSONB, nullable=False),
    Column("decision_type", String(64), nullable=False),
    Column("allocation_summary", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("evidence_refs", JSONB, nullable=False),
    Column("decided_by", String(36), nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "decision_id",
        name="readiness_resource_decision_identity",
    ),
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
        name="readiness_command_idempotency",
    ),
)
