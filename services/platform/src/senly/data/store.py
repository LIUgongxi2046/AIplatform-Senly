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
    Numeric,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Engine

SCHEMA = "data"

metadata = MetaData(schema=SCHEMA)


def scope_columns() -> tuple[Column[Any], ...]:
    return (
        Column("environment_id", String(36), nullable=False),
        Column("organization_id", String(36), nullable=False),
    )


SOURCE_STATUSES = (
    "NORMAL",
    "PARTIAL_FAILED",
    "QUALITY_QUARANTINED",
    "SCHEMA_CHANGED",
    "DELAY_ALERT",
    "CREDENTIAL_ROTATION",
    "MAPPING_PENDING",
)

BATCH_STATUSES = (
    "SUCCEEDED",
    "PARTIAL",
    "QUALITY_QUARANTINED",
    "SCHEMA_BLOCKED",
    "DELAY_RECOVERED",
    "RUNNING",
    "FAILED",
)


def status_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


source_connection = Table(
    "source_connection",
    metadata,
    *scope_columns(),
    Column("source_id", String(64), nullable=False),
    Column(
        "resource_id", PG_UUID(as_uuid=True),
        nullable=False, server_default=text("gen_random_uuid()"),
    ),
    Column("name", String(200), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("system", String(64), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("scope", String(200), nullable=False),
    Column("frequency", String(32), nullable=False),
    Column("watermark_field", String(128), nullable=False),
    Column("key_fields", JSONB, nullable=False),
    Column("license", String(200), nullable=False),
    Column("api_id", String(200), nullable=False),
    Column("credential_ref", String(200), nullable=False),
    Column("schema_version", String(64), nullable=False),
    Column("last_batch_id", String(64)),
    Column("status", String(32), nullable=False),
    Column("read_count", BigInteger, nullable=False, server_default="0"),
    Column("rejected_count", Integer, nullable=False, server_default="0"),
    Column("validation_state", String(16), nullable=False, server_default="NOT_RUN"),
    Column("validated_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    CheckConstraint("version>0", name="source_version_positive"),
    status_check("status", SOURCE_STATUSES, "source_status"),
    CheckConstraint(
        "kind IN ('REST_API','DATABASE_API','FILE','EVENT')", name="source_kind"
    ),
    CheckConstraint(
        "validation_state IN ('NOT_RUN','PASSED','FAILED')", name="source_validation_state"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "source_id", name="source_identity"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "resource_id", name="source_resource_identity"
    ),
)

product_revision = Table(
    "product_revision",
    metadata,
    *scope_columns(),
    Column("resource_id", String(36), nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("source_snapshot", JSONB, nullable=False),
    PrimaryKeyConstraint("environment_id", "organization_id", "resource_id", "revision"),
    CheckConstraint("revision>0", name="data_product_positive_revision"),
)

source_quality_rule = Table(
    "source_quality_rule",
    metadata,
    *scope_columns(),
    Column("source_id", String(64), nullable=False),
    Column("frequency", String(32), nullable=False),
    Column("watermark_field", String(128), nullable=False),
    Column("key_fields", JSONB, nullable=False),
    Column("null_ratio_limit", Numeric(5, 4), nullable=False),
    Column("duplicate_ratio_limit", Numeric(5, 4), nullable=False),
    Column("maximum_age_seconds", Integer, nullable=False),
    Column("deletion_policy", Text, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("updated_by", String(36), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    CheckConstraint("version>0", name="quality_rule_version_positive"),
    CheckConstraint("maximum_age_seconds>0", name="quality_rule_age_positive"),
    CheckConstraint(
        "null_ratio_limit>=0 AND null_ratio_limit<=1", name="quality_rule_null_limit"
    ),
    CheckConstraint(
        "duplicate_ratio_limit>=0 AND duplicate_ratio_limit<=1",
        name="quality_rule_duplicate_limit",
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "source_id", name="quality_rule_identity"
    ),
)

sync_batch = Table(
    "sync_batch",
    metadata,
    *scope_columns(),
    Column("batch_id", String(64), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("mode", String(32), nullable=False),
    Column("read_count", BigInteger, nullable=False),
    Column("accepted_count", BigInteger, nullable=False),
    Column("quarantined_count", BigInteger, nullable=False),
    Column("deduplicated_count", BigInteger, nullable=False),
    Column("status", String(32), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("watermark", String(256), nullable=False),
    Column("reason", Text, nullable=False),
    Column("run_id", String(64)),
    Column("parent_batch_id", String(64)),
    Column("counts_reconciled", Boolean, nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    CheckConstraint("version>0", name="sync_batch_version_positive"),
    CheckConstraint("read_count>=0", name="sync_batch_read_positive"),
    CheckConstraint("accepted_count>=0", name="sync_batch_accepted_positive"),
    CheckConstraint("quarantined_count>=0", name="sync_batch_quarantined_positive"),
    CheckConstraint("deduplicated_count>=0", name="sync_batch_deduplicated_positive"),
    status_check("status", BATCH_STATUSES, "sync_batch_status"),
    CheckConstraint(
        "read_count=accepted_count+quarantined_count+deduplicated_count",
        name="sync_batch_counts",
    ),
    UniqueConstraint("environment_id", "organization_id", "batch_id", name="batch_identity"),
)

sync_evidence = Table(
    "sync_evidence",
    metadata,
    *scope_columns(),
    Column("evidence_id", String(64), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("rule", String(128), nullable=False),
    Column("target", String(256), nullable=False),
    Column("expected", Text, nullable=False),
    Column("handling", Text, nullable=False),
    Column("state", String(32), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "evidence_id", name="evidence_identity"
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "batch_id",
        "ordinal",
        name="evidence_ordinal",
    ),
)

sync_rejection = Table(
    "sync_rejection",
    metadata,
    *scope_columns(),
    Column("rejection_id", String(64), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("subject", String(256), nullable=False),
    Column("field", String(128), nullable=False),
    Column("handling", Text, nullable=False),
    Column("state", String(32), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "rejection_id", name="rejection_identity"
    ),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "batch_id",
        "ordinal",
        name="rejection_ordinal",
    ),
)

sync_checkpoint = Table(
    "sync_checkpoint",
    metadata,
    *scope_columns(),
    Column("source_id", String(64), nullable=False),
    Column("partition_key", String(256), nullable=False),
    Column("cursor_ref", String(256), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("watermark", String(256), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("verified_at", DateTime(timezone=True), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "source_id",
        "partition_key",
        name="checkpoint_identity",
    ),
)

data_consumer = Table(
    "data_consumer",
    metadata,
    *scope_columns(),
    Column("consumer_id", String(64), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("name", String(200), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("revision", String(64), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("open_work_ref", String(128)),
    Column("impact", Text, nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "consumer_id", name="consumer_identity"
    ),
)

structure_change = Table(
    "structure_change",
    metadata,
    *scope_columns(),
    Column("change_id", String(64), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("field", String(128), nullable=False),
    Column("change", String(256), nullable=False),
    Column("compatibility", String(32), nullable=False),
    Column("impact", String(256), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("status", String(32), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "change_id", name="change_identity"
    ),
)

data_table = Table(
    "data_table",
    metadata,
    *scope_columns(),
    Column("table_id", String(64), nullable=False),
    Column("name", String(200), nullable=False),
    Column("owner_name", String(200), nullable=False),
    Column("scope", String(200), nullable=False),
    Column("source_id", String(64), nullable=False),
    Column("version", String(64), nullable=False),
    Column("primary_key", String(128), nullable=False),
    Column("row_policy", String(500), nullable=False),
    Column("field_definitions", JSONB, nullable=False),
    Column("record_count", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("environment_id", "organization_id", "table_id", name="table_identity"),
)

data_record = Table(
    "data_record",
    metadata,
    *scope_columns(),
    Column("table_id", String(64), nullable=False),
    Column("record_id", String(64), nullable=False),
    Column("values", JSONB, nullable=False),
    Column("status", String(32), nullable=False),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", BigInteger, nullable=False, server_default="1"),
    CheckConstraint("version>0", name="record_version_positive"),
    UniqueConstraint(
        "environment_id", "organization_id", "table_id", "record_id", name="record_identity"
    ),
)

data_table_candidate = Table(
    "data_table_candidate",
    metadata,
    *scope_columns(),
    Column("candidate_id", String(64), nullable=False),
    Column("table_id", String(64), nullable=False),
    Column("primary_key", String(128), nullable=False),
    Column("row_policy", String(500), nullable=False),
    Column("field_definitions", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    Column("version", BigInteger, nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "candidate_id", name="candidate_identity"
    ),
)

data_relation = Table(
    "data_relation",
    metadata,
    *scope_columns(),
    Column("relation_id", String(64), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("subject_label", String(200), nullable=False),
    Column("relation_label", String(64), nullable=False),
    Column("object_label", String(200), nullable=False),
    Column("subject_id", String(128), nullable=False),
    Column("object_id", String(128), nullable=False),
    Column("cardinality", String(32), nullable=False),
    Column("constraint_text", String(500), nullable=False),
    Column("impact", String(256), nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "relation_id", name="relation_identity"
    ),
)

recovery_record = Table(
    "recovery_record",
    metadata,
    *scope_columns(),
    Column("recovery_id", String(64), nullable=False),
    Column("run_id", String(64), nullable=False),
    Column("task_title", String(200), nullable=False),
    Column("execution_status", String(32), nullable=False),
    Column("business_status", String(64), nullable=False),
    Column("decision", String(32), nullable=False),
    Column("reason", Text, nullable=False),
    Column("checked", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(36), nullable=False),
    CheckConstraint(
        "decision IN ('CONTINUE','APPROVED','RETURNED')", name="recovery_decision"
    ),
    UniqueConstraint(
        "environment_id", "organization_id", "recovery_id", name="recovery_identity"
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
        name="data_command_idempotency",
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
