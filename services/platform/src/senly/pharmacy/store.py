from datetime import UTC, datetime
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

SCHEMA = "pharmacy"

metadata = MetaData(schema=SCHEMA)

TASK_STATUSES = (
    "待复核",
    "已完成",
    "待处理",
    "退回补件",
    "暂停处理",
    "待专业复核",
    "已归档",
)
CONCLUSIONS = ("资料版本一致", "需补充资料", "转交专业岗位")
DECISIONS = ("确认当前记录", "退回补充材料", "暂缓处理")
MATERIAL_KINDS = ("商品说明书审核资料", "处方材料完整性记录")


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


pharmacy_task = Table(
    "pharmacy_task",
    metadata,
    *scope_columns(),
    Column("task_id", String(64), nullable=False),
    Column("task_number", String(64), nullable=False),
    Column("subject", String(200), nullable=False),
    Column("purpose", String(64), nullable=False),
    Column("material_id", String(64)),
    Column("case_id", String(64)),
    Column("pharmacist_id", String(36), nullable=False),
    Column("pharmacist_name", String(200), nullable=False),
    Column("status", String(32), nullable=False, server_default="待处理"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("status", TASK_STATUSES, "pharmacy_task_status"),
    UniqueConstraint("environment_id", "organization_id", "task_id", name="pharmacy_task_identity"),
    UniqueConstraint(
        "environment_id", "organization_id", "task_number", name="pharmacy_task_number"
    ),
)

pharmacy_material = Table(
    "pharmacy_material",
    metadata,
    *scope_columns(),
    Column("material_id", String(64), nullable=False),
    Column("material_name", String(200), nullable=False),
    Column("material_version", String(64), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("scope", String(200), nullable=False),
    Column("source", String(200), nullable=False),
    Column("document_ref", String(200), nullable=False),
    Column("pharmacist_id", String(36), nullable=False),
    Column("pharmacist_name", String(200), nullable=False),
    Column("version_status", String(32), nullable=False, server_default="当前有效"),
    Column("conflict", String(200), nullable=False, server_default="未发现版本冲突"),
    Column("extracted_fields", JSONB),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    status_check("kind", MATERIAL_KINDS, "pharmacy_material_kind"),
    UniqueConstraint(
        "environment_id", "organization_id", "material_id", name="pharmacy_material_identity"
    ),
)

pharmacy_review = Table(
    "pharmacy_review",
    metadata,
    *scope_columns(),
    Column("review_id", String(64), nullable=False),
    Column("material_id", String(64), nullable=False),
    Column("task_id", String(64), nullable=False),
    Column("conclusion", String(32), nullable=False),
    Column("decision", String(32), nullable=False),
    Column("basis", Text, nullable=False),
    Column("verified", Boolean, nullable=False),
    Column("transfer_position", String(200)),
    Column("reviewer_id", String(36), nullable=False),
    Column("reviewer_name", String(200), nullable=False),
    Column("reviewed_at", DateTime(timezone=True), nullable=False),
    status_check("conclusion", CONCLUSIONS, "pharmacy_review_conclusion"),
    status_check("decision", DECISIONS, "pharmacy_review_decision"),
    UniqueConstraint(
        "environment_id", "organization_id", "review_id", name="pharmacy_review_identity"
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
        name="pharmacy_command_idempotency",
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
