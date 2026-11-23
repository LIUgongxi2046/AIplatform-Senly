import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0050_pharmacy_domain"
down_revision = "0049_semantics_domain"
branch_labels = None
depends_on = None

SCHEMA = "pharmacy"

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
        "pharmacy_task",
        *scope_columns(),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("task_number", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("purpose", sa.String(64), nullable=False),
        sa.Column("material_id", sa.String(64)),
        sa.Column("pharmacist_id", sa.String(36), nullable=False),
        sa.Column("pharmacist_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="待处理"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        status_check("status", TASK_STATUSES, "pharmacy_task_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "task_id", name="pharmacy_task_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "task_number", name="pharmacy_task_number"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "pharmacy_material",
        *scope_columns(),
        sa.Column("material_id", sa.String(64), nullable=False),
        sa.Column("material_name", sa.String(200), nullable=False),
        sa.Column("material_version", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("document_ref", sa.String(200), nullable=False),
        sa.Column("pharmacist_id", sa.String(36), nullable=False),
        sa.Column("pharmacist_name", sa.String(200), nullable=False),
        sa.Column("version_status", sa.String(32), nullable=False, server_default="当前有效"),
        sa.Column("conflict", sa.String(200), nullable=False, server_default="未发现版本冲突"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        status_check("kind", MATERIAL_KINDS, "pharmacy_material_kind"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "material_id", name="pharmacy_material_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "pharmacy_review",
        *scope_columns(),
        sa.Column("review_id", sa.String(64), nullable=False),
        sa.Column("material_id", sa.String(64), nullable=False),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("conclusion", sa.String(32), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("transfer_position", sa.String(200)),
        sa.Column("reviewer_id", sa.String(36), nullable=False),
        sa.Column("reviewer_name", sa.String(200), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        status_check("conclusion", CONCLUSIONS, "pharmacy_review_conclusion"),
        status_check("decision", DECISIONS, "pharmacy_review_decision"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "review_id", name="pharmacy_review_identity"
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
            name="pharmacy_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in ("command", "pharmacy_review", "pharmacy_material", "pharmacy_task"):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
