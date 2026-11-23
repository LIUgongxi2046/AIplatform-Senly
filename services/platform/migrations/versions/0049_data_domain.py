import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049_data_domain"
down_revision = "0048_ontology_domain"
branch_labels = None
depends_on = None

SCHEMA = "data"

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


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def status_check(column: str, values: tuple[str, ...], name: str) -> sa.CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=name)


def upgrade() -> None:
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')

    op.create_table(
        "source_connection",
        *scope_columns(),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("system", sa.String(64), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("frequency", sa.String(32), nullable=False),
        sa.Column("watermark_field", sa.String(128), nullable=False),
        sa.Column("key_fields", postgresql.JSONB(), nullable=False),
        sa.Column("license", sa.String(200), nullable=False),
        sa.Column("api_id", sa.String(200), nullable=False),
        sa.Column("credential_ref", sa.String(200), nullable=False),
        sa.Column("schema_version", sa.String(64), nullable=False),
        sa.Column("last_batch_id", sa.String(64)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("read_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("validation_state", sa.String(16), nullable=False, server_default="NOT_RUN"),
        sa.Column("validated_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.CheckConstraint("version>0", name="source_version_positive"),
        status_check("status", SOURCE_STATUSES, "source_status"),
        sa.CheckConstraint(
            "kind IN ('REST_API','DATABASE_API','FILE','EVENT')", name="source_kind"
        ),
        sa.CheckConstraint(
            "validation_state IN ('NOT_RUN','PASSED','FAILED')",
            name="source_validation_state",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "source_id", name="source_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "source_quality_rule",
        *scope_columns(),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("frequency", sa.String(32), nullable=False),
        sa.Column("watermark_field", sa.String(128), nullable=False),
        sa.Column("key_fields", postgresql.JSONB(), nullable=False),
        sa.Column("null_ratio_limit", sa.Numeric(5, 4), nullable=False),
        sa.Column("duplicate_ratio_limit", sa.Numeric(5, 4), nullable=False),
        sa.Column("maximum_age_seconds", sa.Integer(), nullable=False),
        sa.Column("deletion_policy", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.CheckConstraint("version>0", name="quality_rule_version_positive"),
        sa.CheckConstraint("maximum_age_seconds>0", name="quality_rule_age_positive"),
        sa.CheckConstraint(
            "null_ratio_limit>=0 AND null_ratio_limit<=1", name="quality_rule_null_limit"
        ),
        sa.CheckConstraint(
            "duplicate_ratio_limit>=0 AND duplicate_ratio_limit<=1",
            name="quality_rule_duplicate_limit",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "source_id", name="quality_rule_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "sync_batch",
        *scope_columns(),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(32), nullable=False),
        sa.Column("read_count", sa.BigInteger(), nullable=False),
        sa.Column("accepted_count", sa.BigInteger(), nullable=False),
        sa.Column("quarantined_count", sa.BigInteger(), nullable=False),
        sa.Column("deduplicated_count", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("watermark", sa.String(256), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("run_id", sa.String(64)),
        sa.Column("parent_batch_id", sa.String(64)),
        sa.Column("counts_reconciled", sa.Boolean(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.CheckConstraint("version>0", name="sync_batch_version_positive"),
        sa.CheckConstraint("read_count>=0", name="sync_batch_read_positive"),
        sa.CheckConstraint("accepted_count>=0", name="sync_batch_accepted_positive"),
        sa.CheckConstraint("quarantined_count>=0", name="sync_batch_quarantined_positive"),
        sa.CheckConstraint("deduplicated_count>=0", name="sync_batch_deduplicated_positive"),
        status_check("status", BATCH_STATUSES, "sync_batch_status"),
        sa.CheckConstraint(
            "read_count=accepted_count+quarantined_count+deduplicated_count",
            name="sync_batch_counts",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "batch_id", name="batch_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "sync_evidence",
        *scope_columns(),
        sa.Column("evidence_id", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("rule", sa.String(128), nullable=False),
        sa.Column("target", sa.String(256), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("handling", sa.Text(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "evidence_id", name="evidence_identity"
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "batch_id",
            "ordinal",
            name="evidence_ordinal",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "sync_rejection",
        *scope_columns(),
        sa.Column("rejection_id", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(256), nullable=False),
        sa.Column("field", sa.String(128), nullable=False),
        sa.Column("handling", sa.Text(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "rejection_id", name="rejection_identity"
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "batch_id",
            "ordinal",
            name="rejection_ordinal",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "sync_checkpoint",
        *scope_columns(),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("partition_key", sa.String(256), nullable=False),
        sa.Column("cursor_ref", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("watermark", sa.String(256), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "source_id",
            "partition_key",
            name="checkpoint_identity",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "data_consumer",
        *scope_columns(),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("open_work_ref", sa.String(128)),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "consumer_id", name="consumer_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "structure_change",
        *scope_columns(),
        sa.Column("change_id", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("field", sa.String(128), nullable=False),
        sa.Column("change", sa.String(256), nullable=False),
        sa.Column("compatibility", sa.String(32), nullable=False),
        sa.Column("impact", sa.String(256), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "change_id", name="change_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "data_table",
        *scope_columns(),
        sa.Column("table_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("primary_key", sa.String(128), nullable=False),
        sa.Column("row_policy", sa.String(500), nullable=False),
        sa.Column("field_definitions", postgresql.JSONB(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "table_id", name="table_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "data_record",
        *scope_columns(),
        sa.Column("table_id", sa.String(64), nullable=False),
        sa.Column("record_id", sa.String(64), nullable=False),
        sa.Column("values", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.CheckConstraint("version>0", name="record_version_positive"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "table_id",
            "record_id",
            name="record_identity",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "data_table_candidate",
        *scope_columns(),
        sa.Column("candidate_id", sa.String(64), nullable=False),
        sa.Column("table_id", sa.String(64), nullable=False),
        sa.Column("primary_key", sa.String(128), nullable=False),
        sa.Column("row_policy", sa.String(500), nullable=False),
        sa.Column("field_definitions", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "candidate_id", name="candidate_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "data_relation",
        *scope_columns(),
        sa.Column("relation_id", sa.String(64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("subject_label", sa.String(200), nullable=False),
        sa.Column("relation_label", sa.String(64), nullable=False),
        sa.Column("object_label", sa.String(200), nullable=False),
        sa.Column("subject_id", sa.String(128), nullable=False),
        sa.Column("object_id", sa.String(128), nullable=False),
        sa.Column("cardinality", sa.String(32), nullable=False),
        sa.Column("constraint_text", sa.String(500), nullable=False),
        sa.Column("impact", sa.String(256), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "relation_id", name="relation_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "recovery_record",
        *scope_columns(),
        sa.Column("recovery_id", sa.String(64), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("task_title", sa.String(200), nullable=False),
        sa.Column("execution_status", sa.String(32), nullable=False),
        sa.Column("business_status", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("checked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "decision IN ('CONTINUE','APPROVED','RETURNED')", name="recovery_decision"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "recovery_id", name="recovery_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("command_id", sa.String(36), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
            name="data_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in (
        "command",
        "recovery_record",
        "data_relation",
        "data_table_candidate",
        "data_record",
        "data_table",
        "structure_change",
        "data_consumer",
        "sync_checkpoint",
        "sync_rejection",
        "sync_evidence",
        "sync_batch",
        "source_quality_rule",
        "source_connection",
    ):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
