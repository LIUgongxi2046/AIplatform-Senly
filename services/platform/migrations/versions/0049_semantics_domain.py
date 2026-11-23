import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049_semantics_domain"
down_revision = "0048_ontology_domain"
branch_labels = None
depends_on = None

SCHEMA = "semantics"

METRIC_STATUSES = ("Draft", "Published", "Disabled")
MAPPING_STATUSES = ("PendingVerification", "Verified", "Published")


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
        "metric_definition",
        *scope_columns(),
        sa.Column("metric_id", sa.String(64), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("identifier", sa.String(64), nullable=False),
        sa.Column("formula", sa.Text(), nullable=False),
        sa.Column("dimensions", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(16), nullable=False),
        sa.Column("time_boundary", sa.Text(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("source_ref", sa.String(200), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("calculation_scope", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="Draft"),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint("version>0", name="metric_version_positive"),
        status_check("status", METRIC_STATUSES, "metric_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "metric_id", name="metric_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "object_mapping",
        *scope_columns(),
        sa.Column("mapping_id", sa.String(64), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("identifier", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(200), nullable=False),
        sa.Column("unified_id", sa.String(200), nullable=False),
        sa.Column("unit_rule", sa.String(64), nullable=False),
        sa.Column("constraint_text", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("source_ref", sa.String(200), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PendingVerification"),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint("version>0", name="mapping_version_positive"),
        status_check("status", MAPPING_STATUSES, "mapping_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "mapping_id", name="mapping_identity"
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
            name="semantics_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in ("command", "object_mapping", "metric_definition"):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
