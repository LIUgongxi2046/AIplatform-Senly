import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0048_ontology_domain"
down_revision = "0047_support_domain"
branch_labels = None
depends_on = None

SCHEMA = "ontology"

OBJECT_STATUSES = ("Draft", "Validating", "Ready", "Published", "Disabled", "Failed")
OBJECT_KINDS = ("OBJECT_TYPE", "RELATION_TYPE", "METRIC", "IDENTITY_MAPPING")
RULE_KINDS = ("COMPUTATION_RULE", "ACTION")
VALIDATION_STATES = ("NOT_RUN", "PASSED", "FAILED")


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
        "object_definition",
        *scope_columns(),
        sa.Column("object_id", sa.String(64), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("identifier", sa.String(64), nullable=False),
        sa.Column("fields_text", sa.Text(), nullable=False),
        sa.Column("relation_endpoint", sa.Text(), nullable=False),
        sa.Column("cardinality", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("source_mapping", sa.Text(), nullable=False),
        sa.Column("permission", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="Draft"),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("validation_state", sa.String(16), nullable=False, server_default="NOT_RUN"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint("version>0", name="object_version_positive"),
        status_check("status", OBJECT_STATUSES, "object_status"),
        status_check("kind", OBJECT_KINDS, "object_kind"),
        status_check("validation_state", VALIDATION_STATES, "object_validation_state"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "object_id", name="object_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "rule_definition",
        *scope_columns(),
        sa.Column("rule_id", sa.String(64), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("inputs_text", sa.Text(), nullable=False),
        sa.Column("outputs_text", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("approval", sa.Text(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("unique_key", sa.String(128), nullable=False),
        sa.Column("completion_state", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="Draft"),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("validation_state", sa.String(16), nullable=False, server_default="NOT_RUN"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint("version>0", name="rule_version_positive"),
        status_check("status", OBJECT_STATUSES, "rule_status"),
        status_check("kind", RULE_KINDS, "rule_kind"),
        status_check("validation_state", VALIDATION_STATES, "rule_validation_state"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "rule_id", name="rule_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "object_relation",
        *scope_columns(),
        sa.Column("relation_id", sa.String(64), nullable=False),
        sa.Column("subject_id", sa.String(128), nullable=False),
        sa.Column("object_id", sa.String(128), nullable=False),
        sa.Column("relation_label", sa.String(64), nullable=False),
        sa.Column("cardinality", sa.String(32), nullable=False),
        sa.Column("constraint_text", sa.String(500), nullable=False),
        sa.Column("source_batch", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="Active"),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        status_check("status", ("Active", "Expired", "Disabled"), "relation_status"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "relation_id", name="relation_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "consumer",
        *scope_columns(),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "consumer_id", name="consumer_identity"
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
            name="ontology_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in ("command", "consumer", "object_relation", "rule_definition", "object_definition"):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
