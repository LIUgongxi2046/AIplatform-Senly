import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049_acceptance_domain"
down_revision = "0048_ontology_domain"
branch_labels = None
depends_on = None

SCHEMA = "acceptance"

ACCEPTANCE_STATES = (
    "Draft",
    "Running",
    "ReviewPending",
    "Passed",
    "Conditional",
    "Rejected",
    "Blocked",
)
ITEM_STATES = ("Passed", "Failed", "NOT_RUN", "PendingReview", "Blocked", "NOT_APPLICABLE")
INDEPENDENCE = ("Independent", "Assisted", "SharedAccount", "Unknown", "NOT_RUN")
HANDOVER_STATES = ("Draft", "Running", "ReviewPending", "Received", "Rejected", "Blocked")
SUPPORT_TERMS = ("FIXED_TERM", "ONGOING")


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def state_check(column: str, values: tuple[str, ...], name: str) -> sa.CheckConstraint:
    allowed = ",".join("'" + value + "'" for value in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=name)


def upgrade() -> None:
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')

    op.create_table(
        "acceptance",
        *scope_columns(),
        sa.Column("acceptance_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("scene_id", sa.String(64), nullable=False),
        sa.Column("scene_title", sa.String(200), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("approved_scope", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("config_version", sa.String(64), nullable=False),
        sa.Column("fixed_count", sa.Integer(), nullable=False),
        sa.Column("target_environment", sa.String(32), nullable=False),
        sa.Column("task_set_source", sa.Text(), nullable=False),
        sa.Column("expected_conditions", sa.Text(), nullable=False),
        sa.Column("review_decision", sa.String(32)),
        sa.Column("result_diff", sa.Text()),
        sa.Column("evidence_ref", sa.String(200)),
        sa.Column("handling_basis", sa.Text()),
        sa.Column("state", sa.String(32), nullable=False, server_default="Draft"),
        sa.Column("full_scope_received", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("remaining_conditions", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version>0", name="acceptance_version_positive"),
        sa.CheckConstraint("fixed_count>=0", name="acceptance_fixed_count_nonnegative"),
        state_check("state", ACCEPTANCE_STATES, "acceptance_state"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "acceptance_id", name="acceptance_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "verification_item",
        *scope_columns(),
        sa.Column("item_id", sa.String(36), nullable=False),
        sa.Column("acceptance_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("assertion", sa.Text(), nullable=False),
        sa.Column("requested_result", sa.String(32), nullable=False),
        sa.Column("actual_result_ref", sa.String(200)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("independence", sa.String(32), nullable=False, server_default="NOT_RUN"),
        sa.Column("recorded_by", sa.String(36), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version>0", name="item_version_positive"),
        state_check("requested_result", ITEM_STATES, "item_requested_result"),
        state_check("independence", INDEPENDENCE, "item_independence"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "item_id", name="item_identity"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "handover",
        *scope_columns(),
        sa.Column("handover_id", sa.String(36), nullable=False),
        sa.Column("acceptance_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("receiver_team", sa.Text(), nullable=False),
        sa.Column("asset_package", sa.Text(), nullable=False),
        sa.Column("independent_operations", sa.Text(), nullable=False),
        sa.Column("support_term", sa.String(32), nullable=False),
        sa.Column("support_ends_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_ref", sa.String(200), nullable=False),
        sa.Column("handling_basis", sa.Text(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="Draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version>0", name="handover_version_positive"),
        state_check("state", HANDOVER_STATES, "handover_state"),
        state_check("support_term", SUPPORT_TERMS, "handover_support_term"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "handover_id", name="handover_identity"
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
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
            name="acceptance_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in ("command", "handover", "verification_item", "acceptance"):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
