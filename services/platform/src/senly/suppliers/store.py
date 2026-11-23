from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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

SCHEMA = "suppliers"

metadata = MetaData(schema=SCHEMA)

SUPPLIER_STATUSES = ("已核查", "待复核")
DECISIONS = ("确认当前记录", "退回补充材料", "暂缓处理")
SUBMISSION_STATUSES = ("待提交", "已提交", "结果未知")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


supplier_profile = Table(
    "supplier_profile",
    metadata,
    *scope_columns(),
    Column("supplier_id", String(64), nullable=False),
    Column("supplier_name", String(200), nullable=False),
    Column("archive_number", String(64), nullable=False),
    Column("material_count", Integer, nullable=False),
    Column("qualification_expiry", String(32), nullable=False),
    Column("status", String(32), nullable=False, server_default="待复核"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", SUPPLIER_STATUSES, "supplier_profile_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "supplier_id", name="supplier_profile_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "archive_number", name="supplier_archive_number"
    ),
)

supplier_material = Table(
    "supplier_material",
    metadata,
    *scope_columns(),
    Column("material_id", String(64), nullable=False),
    Column("supplier_id", String(64), nullable=False),
    Column("material_type", String(64), nullable=False),
    Column("material_version", String(64), nullable=False),
    Column("expiry", String(32), nullable=False),
    Column("check_result", String(64), nullable=False),
    Column("source_location", String(200), nullable=False),
    Column("extracted_value", String(200), nullable=False),
    Column("audited_value", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "material_id", name="supplier_material_identity"
    ),
)

supplier_review = Table(
    "supplier_review",
    metadata,
    *scope_columns(),
    Column("review_id", String(64), nullable=False),
    Column("supplier_id", String(64), nullable=False),
    Column("material_id", String(64), nullable=False),
    Column("decision", String(32), nullable=False),
    Column("basis", Text, nullable=False),
    Column("reviewer_id", String(36), nullable=False),
    Column("reviewer_name", String(200), nullable=False),
    Column("reviewed_at", DateTime(timezone=True), nullable=False),
    status_check("decision", DECISIONS, "supplier_review_decision"),
    UniqueConstraint(
        "environment_id", "organization_id", "review_id", name="supplier_review_identity"
    ),
)

supplier_submission = Table(
    "supplier_submission",
    metadata,
    *scope_columns(),
    Column("submission_id", String(64), nullable=False),
    Column("supplier_id", String(64), nullable=False),
    Column("material_id", String(64), nullable=False),
    Column("confirmant_name", String(200), nullable=False),
    Column("conclusion", String(200), nullable=False),
    Column("original_application", String(64), nullable=False),
    Column("request_number", String(64), nullable=False),
    Column("scope", Text, nullable=False),
    Column("condition", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default="待提交"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", SUBMISSION_STATUSES, "supplier_submission_status"),
    UniqueConstraint(
        "environment_id", "organization_id", "submission_id", name="supplier_submission_identity"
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
        name="suppliers_command_idempotency",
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
