import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0052_adoption_domain"
down_revision = "0051_suppliers_domain"
branch_labels = None
depends_on = None

SCHEMA = "adoption"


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
        "adoption_cohort",
        *identity_columns("cohort_id"),
        sa.Column("name", sa.String(4000), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("use_case_id", sa.String(36)),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("task_set_snapshot_ref", sa.String(36), nullable=False),
        sa.Column("eligibility_rule_version", sa.String(36), nullable=False),
        sa.Column("baseline_ref", sa.String(36)),
        sa.Column("comparison_ref", sa.String(36)),
        sa.Column("measurement_policy_ref", sa.String(36), nullable=False),
        sa.Column("verification_ref", sa.String(36)),
        sa.Column("business_confirmation_ref", sa.String(36)),
        schema=SCHEMA,
    )

    op.create_table(
        "adoption_task",
        *scope_columns(),
        sa.Column("record_id", sa.String(36), nullable=False),
        sa.Column("task_cohort_id", sa.String(36), nullable=False),
        sa.Column("recorded_by", sa.String(36), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("business_key", sa.String(4000), nullable=False),
        sa.Column("source_task_ref", sa.String(4000), nullable=False),
        sa.Column("run_id", sa.String(36)),
        sa.Column("eligible", sa.Boolean(), nullable=False),
        sa.Column("entered_ai", sa.Boolean(), nullable=False),
        sa.Column("adoption", sa.String(16), nullable=False),
        sa.Column("business_complete", sa.Boolean(), nullable=False),
        sa.Column("quality_accepted", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(4000), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("supersedes_record_id", sa.String(36)),
        schema=SCHEMA,
    )

    op.create_table(
        "value_record",
        *identity_columns("value_record_id"),
        sa.Column("task_cohort_id", sa.String(36), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("measurement_policy_ref", sa.String(36), nullable=False),
        sa.Column("baseline_ref", sa.String(36)),
        sa.Column("comparison_ref", sa.String(36)),
        sa.Column("full_time_ref", sa.String(36)),
        sa.Column("cost_ref", sa.String(36)),
        sa.Column("cash_benefit_ref", sa.String(36)),
        sa.Column("released_hours_ref", sa.String(36)),
        sa.Column("working_capital_ref", sa.String(36)),
        sa.Column("incremental_revenue_ref", sa.String(36)),
        sa.Column("profit_contribution_ref", sa.String(36)),
        sa.Column("allocation_policy_ref", sa.String(36), nullable=False),
        sa.Column("attribution_limits", sa.String(4000), nullable=False),
        sa.Column("measurement_kind", sa.String(16), nullable=False),
        sa.Column("assumptions_ref", sa.String(36)),
        sa.Column("calculation_state", sa.String(32), nullable=False),
        sa.Column("calculation_result_ref", sa.String(36)),
        sa.Column("verification_ref", sa.String(36)),
        sa.Column("finance_decision_ref", sa.String(36)),
        sa.Column("confirmed_by", sa.String(36)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "support_item",
        *identity_columns("support_item_id"),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("run_id", sa.String(36)),
        sa.Column("device_id", sa.String(36)),
        sa.Column("task_cohort_id", sa.String(36)),
        sa.Column("evidence_permission_ref", sa.String(36)),
        sa.Column("contact_ref", sa.String(36), nullable=False),
        sa.Column("requester_id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(36)),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("resolution_ref", sa.String(36)),
        sa.Column("asset_version_ref", sa.String(36)),
        sa.Column("support_effort_ref", sa.String(36)),
        sa.Column("notification_ref", sa.String(36)),
        sa.Column("verification_ref", sa.String(36)),
        sa.Column("confirmation_ref", sa.String(36)),
        sa.Column("confirmed_by", sa.String(36)),
        schema=SCHEMA,
    )

    op.create_table(
        "expansion_review",
        *identity_columns("expansion_review_id"),
        sa.Column("scene_id", sa.String(36)),
        sa.Column("new_scope", sa.String(500), nullable=False),
        sa.Column("differences", sa.Text(), nullable=False),
        sa.Column("tests_and_receivers", sa.Text(), nullable=False),
        sa.Column("budget", sa.String(64), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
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
            name="adoption_command_idempotency",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in (
        "command",
        "expansion_review",
        "support_item",
        "value_record",
        "adoption_task",
        "adoption_cohort",
    ):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
