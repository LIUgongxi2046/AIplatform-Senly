import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0041_operations_domain"
down_revision = "0040_opportunities_domain"
branch_labels = None
depends_on = None

SCHEMA = "operations"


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
        "metric_definition",
        *identity_columns("definition_id"),
        sa.Column("metric_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("formula", sa.Text(), nullable=False),
        sa.Column("dimensions", postgresql.JSONB(), nullable=False),
        sa.Column("metric_version", sa.String(32), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("precision", sa.Integer(), nullable=False),
        sa.Column("quality_state", sa.String(24), nullable=False),
        sa.Column("mapping_version", sa.String(32), nullable=False),
        sa.Column("missing_reason", sa.Text()),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "metric_code",
            "metric_version",
            name="metric_definition_version",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "metric_query",
        *identity_columns("query_id"),
        sa.Column("scope_label", sa.String(200), nullable=False),
        sa.Column("store_ids", postgresql.JSONB(), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False),
        sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("metric_version", sa.String(32), nullable=False),
        sa.Column("mapping_version", sa.String(32), nullable=False),
        sa.Column("quality_state", sa.String(24), nullable=False),
        sa.Column("missing_reason", sa.Text()),
        sa.Column("conclusion_allowed", sa.Boolean(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column("ranking", postgresql.JSONB(), nullable=False),
        sa.Column("trend", postgresql.JSONB(), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "metric_query_scope",
        "metric_query",
        ["environment_id", "organization_id", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "analysis_issue",
        *identity_columns("issue_id"),
        sa.Column("issue_number", sa.String(32), nullable=False),
        sa.Column("query_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("evidence_ref", sa.String(200), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("metric_code", sa.String(64), nullable=False),
        sa.Column("metric_version", sa.String(32), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("scope", sa.String(500), nullable=False),
        sa.Column("verification_materials", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "issue_number",
            name="analysis_issue_number",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "inventory_exception",
        *identity_columns("case_id"),
        sa.Column("case_number", sa.String(32), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("store_id", sa.String(36), nullable=False),
        sa.Column("store_name", sa.String(200), nullable=False),
        sa.Column("exception_type", sa.String(32), nullable=False),
        sa.Column("current_stock", sa.Numeric(14, 2), nullable=False),
        sa.Column("safety_stock", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("batch", sa.String(64), nullable=False),
        sa.Column("daily_sales", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("rule_version", sa.String(32), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "case_number",
            name="inventory_exception_number",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "inventory_exception_status",
        "inventory_exception",
        ["environment_id", "organization_id", "status", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "inventory_recommendation",
        *identity_columns("recommendation_id"),
        sa.Column("case_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("rule_version", sa.String(32), nullable=False),
        sa.Column("snapshot_version", sa.String(64), nullable=False),
        sa.Column("source_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("modification_reason", sa.Text(), nullable=False),
        sa.Column("confirmed_by", sa.String(36)),
        sa.Column("confirmed_name", sa.String(200)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "recommendation_id",
            "revision",
            name="inventory_recommendation_revision",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "inventory_recommendation_case",
        "inventory_recommendation",
        ["environment_id", "organization_id", "case_id", "revision"],
        schema=SCHEMA,
    )

    op.create_table(
        "approval_application",
        *identity_columns("approval_id"),
        sa.Column("case_id", sa.String(36), nullable=False),
        sa.Column("recommendation_id", sa.String(36), nullable=False),
        sa.Column("recommendation_revision", sa.BigInteger(), nullable=False),
        sa.Column("approval_number", sa.String(32), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("applicant_id", sa.String(36), nullable=False),
        sa.Column("applicant_name", sa.String(200), nullable=False),
        sa.Column("approver_id", sa.String(36), nullable=False),
        sa.Column("approver_name", sa.String(200), nullable=False),
        sa.Column("original_flow", sa.String(200), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("parameter_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("decision", sa.String(24)),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.String(36)),
        sa.Column("decided_name", sa.String(200)),
        sa.Column("authority_ref", sa.String(64)),
        sa.Column("external_ref", sa.String(64), nullable=False),
        sa.Column("resource_check", sa.Text(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "approval_number",
            name="approval_application_number",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "approval_application_case",
        "approval_application",
        ["environment_id", "organization_id", "case_id", "status"],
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
        "approval_application",
        "inventory_recommendation",
        "inventory_exception",
        "analysis_issue",
        "metric_query",
        "metric_definition",
    ):
        op.drop_table(name, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
