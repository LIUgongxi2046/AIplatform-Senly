import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0042_fulfillment_domain"
down_revision = "0041_operations_domain"
branch_labels = None
depends_on = None

SCHEMA = "fulfillment"


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def identity_columns(key: str) -> list[sa.Column]:
    return [
        *scope_columns(),
        sa.Column(key, sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')

    op.create_table(
        "source_request",
        *identity_columns("request_id"),
        sa.Column("request_number", sa.String(40), nullable=False),
        sa.Column("case_id", sa.String(36), nullable=False),
        sa.Column("case_number", sa.String(32), nullable=False),
        sa.Column("approval_id", sa.String(36), nullable=False),
        sa.Column("approval_number", sa.String(40), nullable=False),
        sa.Column("approval_parameter_digest", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_digest", sa.String(64), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("store_id", sa.String(36), nullable=False),
        sa.Column("store_name", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("approver_id", sa.String(36), nullable=False),
        sa.Column("approver_name", sa.String(200), nullable=False),
        sa.Column("approval_valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approval_decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("run_ref", sa.String(64)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_code", sa.String(64)),
        sa.Column("last_error_message", sa.Text()),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("current_stock", sa.Numeric(14, 2), nullable=False),
        sa.Column("stock_unit", sa.String(16), nullable=False),
        sa.Column("stock_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "request_number",
            name="source_request_number",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "idempotency_key",
            name="source_request_idempotency",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "source_request_scope",
        "source_request",
        ["environment_id", "organization_id", "state"],
        schema=SCHEMA,
    )

    op.create_table(
        "source_document",
        *identity_columns("document_id"),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("document_number", sa.String(64), nullable=False),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("source_event_id", sa.String(64), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "document_number",
            name="source_document_number",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "request_id",
            name="source_document_request",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "execution_event",
        *scope_columns(),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("state_label", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("source_event_id", sa.String(64)),
        sa.Column("source_version", sa.String(64)),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("evidence_ref", sa.String(200)),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "request_id",
            "sequence",
            name="execution_event_sequence",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "source_event_id",
            name="execution_event_source",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "receipt_evidence",
        *scope_columns(),
        sa.Column("evidence_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("document_id", sa.String(36)),
        sa.Column("source_event_id", sa.String(64), nullable=False),
        sa.Column("request_number", sa.String(40), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=False),
        sa.Column("output_summary", sa.Text(), nullable=False),
        sa.Column("result_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.Column("passed_count", sa.Integer(), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("integrity_state", sa.String(24), nullable=False),
        sa.Column("evidence_ref", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("evidence_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "request_id",
            name="receipt_evidence_request",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "fulfillment_record",
        *identity_columns("fulfillment_id"),
        sa.Column("fulfillment_number", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(36)),
        sa.Column("document_id", sa.String(36)),
        sa.Column("document_number", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(36)),
        sa.Column("case_number", sa.String(32)),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("store_id", sa.String(36), nullable=False),
        sa.Column("store_name", sa.String(200), nullable=False),
        sa.Column("warehouse", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("ordered_quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("shipped_quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("received_quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("quality_state", sa.String(24), nullable=False),
        sa.Column("quality_note", sa.Text()),
        sa.Column("expected_arrival", sa.DateTime(timezone=True)),
        sa.Column("source_version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("responsible_id", sa.String(36), nullable=False),
        sa.Column("responsible_name", sa.String(200), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "fulfillment_number",
            name="fulfillment_number",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "document_id",
            name="fulfillment_document",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "fulfillment_scope",
        "fulfillment_record",
        ["environment_id", "organization_id", "status"],
        schema=SCHEMA,
    )

    op.create_table(
        "fulfillment_event",
        *scope_columns(),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("fulfillment_id", sa.String(36), nullable=False),
        sa.Column("source_event_id", sa.String(64), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("shipped_quantity", sa.Numeric(14, 2)),
        sa.Column("received_quantity", sa.Numeric(14, 2)),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("ignore_reason", sa.Text()),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "source_event_id",
            name="fulfillment_event_source",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "fulfillment_event_record",
        "fulfillment_event",
        ["environment_id", "organization_id", "fulfillment_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "difference_record",
        *identity_columns("difference_id"),
        sa.Column("fulfillment_id", sa.String(36), nullable=False),
        sa.Column("difference_number", sa.String(48), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("responsible_id", sa.String(36), nullable=False),
        sa.Column("responsible_name", sa.String(200), nullable=False),
        sa.Column("resolution", sa.Text()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("source_flow", sa.String(200), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "difference_number",
            name="difference_number",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "difference_fulfillment",
        "difference_record",
        ["environment_id", "organization_id", "fulfillment_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "completion_review",
        *scope_columns(),
        sa.Column("review_id", sa.String(36), nullable=False),
        sa.Column("fulfillment_id", sa.String(36), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("pending_items", postgresql.JSONB(), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("actor_name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("review_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "completion_review_record",
        "completion_review",
        ["environment_id", "organization_id", "fulfillment_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "business_acceptance",
        *scope_columns(),
        sa.Column("acceptance_id", sa.String(36), nullable=False),
        sa.Column("run_ref", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(36)),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("confirmed_by", sa.String(36), nullable=False),
        sa.Column("confirmed_name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("acceptance_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "business_acceptance_run",
        "business_acceptance",
        ["environment_id", "organization_id", "run_ref"],
        schema=SCHEMA,
    )

    op.create_table(
        "recovery_record",
        *scope_columns(),
        sa.Column("record_id", sa.String(36), nullable=False),
        sa.Column("subject_type", sa.String(24), nullable=False),
        sa.Column("subject_id", sa.String(64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("actor_name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("record_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "recovery_subject",
        "recovery_record",
        ["environment_id", "organization_id", "subject_type", "subject_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("command_id", sa.String(36), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
            name="command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for name in (
        "command",
        "recovery_record",
        "business_acceptance",
        "completion_review",
        "difference_record",
        "fulfillment_event",
        "fulfillment_record",
        "receipt_evidence",
        "execution_event",
        "source_document",
        "source_request",
    ):
        op.drop_table(name, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
