import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0051_suppliers_domain"
down_revision = "0050_pharmacy_domain"
branch_labels = None
depends_on = None

SCHEMA = "suppliers"

SUPPLIER_STATUSES = ("已核查", "待复核")
DECISIONS = ("确认当前记录", "退回补充材料", "暂缓处理")
SUBMISSION_STATUSES = ("待提交", "已提交", "结果未知")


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
        "supplier_profile",
        *scope_columns(),
        sa.Column("supplier_id", sa.String(64), nullable=False),
        sa.Column("supplier_name", sa.String(200), nullable=False),
        sa.Column("archive_number", sa.String(64), nullable=False),
        sa.Column("material_count", sa.Integer(), nullable=False),
        sa.Column("qualification_expiry", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="待复核"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        status_check("status", SUPPLIER_STATUSES, "supplier_profile_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "supplier_id", name="supplier_profile_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "archive_number", name="supplier_archive_number"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "supplier_material",
        *scope_columns(),
        sa.Column("material_id", sa.String(64), nullable=False),
        sa.Column("supplier_id", sa.String(64), nullable=False),
        sa.Column("material_type", sa.String(64), nullable=False),
        sa.Column("material_version", sa.String(64), nullable=False),
        sa.Column("expiry", sa.String(32), nullable=False),
        sa.Column("check_result", sa.String(64), nullable=False),
        sa.Column("source_location", sa.String(200), nullable=False),
        sa.Column("extracted_value", sa.String(200), nullable=False),
        sa.Column("audited_value", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "material_id", name="supplier_material_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "supplier_review",
        *scope_columns(),
        sa.Column("review_id", sa.String(64), nullable=False),
        sa.Column("supplier_id", sa.String(64), nullable=False),
        sa.Column("material_id", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(36), nullable=False),
        sa.Column("reviewer_name", sa.String(200), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        status_check("decision", DECISIONS, "supplier_review_decision"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "review_id", name="supplier_review_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "supplier_submission",
        *scope_columns(),
        sa.Column("submission_id", sa.String(64), nullable=False),
        sa.Column("supplier_id", sa.String(64), nullable=False),
        sa.Column("material_id", sa.String(64), nullable=False),
        sa.Column("confirmant_name", sa.String(200), nullable=False),
        sa.Column("conclusion", sa.String(200), nullable=False),
        sa.Column("original_application", sa.String(64), nullable=False),
        sa.Column("request_number", sa.String(64), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("condition", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="待提交"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        status_check("status", SUBMISSION_STATUSES, "supplier_submission_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "submission_id", name="supplier_submission_identity"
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
            name="suppliers_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in (
        "command",
        "supplier_submission",
        "supplier_review",
        "supplier_material",
        "supplier_profile",
    ):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
