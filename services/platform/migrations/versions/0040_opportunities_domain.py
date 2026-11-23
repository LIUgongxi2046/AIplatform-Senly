import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0040_opportunities_domain"
down_revision = "0039_knowledge_lifecycle"
branch_labels = None
depends_on = None

SCHEMA = "opportunities"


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
        "service_request",
        *identity_columns("request_id"),
        sa.Column("request_number", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("system", sa.String(64), nullable=False),
        sa.Column("scope", sa.String(500), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("acceptance", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("department", sa.String(200), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("assignee_id", sa.String(36)),
        sa.Column("assignee_name", sa.String(200)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attachments", postgresql.JSONB(), nullable=False),
        sa.Column("criteria", postgresql.JSONB(), nullable=False),
        sa.Column("timeline", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "request_number"
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "planning_scene",
        *identity_columns("scene_id"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("owner_name", sa.String(200), nullable=False),
        sa.Column("system", sa.String(200), nullable=False),
        sa.Column("scope", sa.String(500), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("readiness_ref", sa.String(36)),
        sa.Column("readiness_revision", sa.BigInteger()),
        sa.Column("value_record_ref", sa.String(36)),
        sa.Column("latest_score", sa.Numeric(5, 2)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("dependencies", postgresql.JSONB(), nullable=False),
        sa.Column("criteria", postgresql.JSONB(), nullable=False),
        sa.Column("budget", sa.Numeric(14, 2)),
        sa.Column("published_version", sa.String(64), nullable=False),
        sa.UniqueConstraint("environment_id", "organization_id", "title"),
        schema=SCHEMA,
    )

    op.create_table(
        "scene_evidence",
        *identity_columns("evidence_id"),
        sa.Column("scene_id", sa.String(36)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source", sa.String(500), nullable=False),
        sa.Column("published_on", sa.Date()),
        sa.Column("checked_on", sa.Date()),
        sa.Column("version_label", sa.String(64), nullable=False),
        sa.Column("industry_fact", sa.Text(), nullable=False),
        sa.Column("limits", sa.Text(), nullable=False),
        sa.Column("business_step", sa.String(500), nullable=False),
        sa.Column("locator", sa.String(1000), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "scene_score",
        *identity_columns("score_id"),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("value_points", sa.Integer()),
        sa.Column("data_points", sa.Integer()),
        sa.Column("frequency_points", sa.Integer()),
        sa.Column("delivery_points", sa.Integer()),
        sa.Column("weighted_score", sa.Numeric(5, 2)),
        sa.Column("score_state", sa.String(16), nullable=False),
        sa.Column("readiness_ref", sa.String(36)),
        sa.Column("value_record_ref", sa.String(36)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(36), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "scene_roadmap",
        *identity_columns("roadmap_id"),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("near_term_goal", sa.Text(), nullable=False),
        sa.Column("long_term_goal", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(32), nullable=False),
        sa.Column("dependencies", postgresql.JSONB(), nullable=False),
        sa.Column("resources", postgresql.JSONB(), nullable=False),
        sa.Column("acceptance_conditions", sa.Text(), nullable=False),
        sa.Column("receiver_id", sa.String(36), nullable=False),
        sa.Column("receiver_name", sa.String(200), nullable=False),
        sa.Column("decision_version", sa.String(64), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "scene_review",
        *identity_columns("review_id"),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False),
        sa.Column("scope", sa.String(500), nullable=False),
        sa.Column("readiness_ref", sa.String(36)),
        sa.Column("readiness_revision", sa.BigInteger()),
        sa.Column("value_record_ref", sa.String(36)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "scene_exit",
        *identity_columns("exit_id"),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("scope", sa.String(500), nullable=False),
        sa.Column("open_items", sa.Text(), nullable=False),
        sa.Column("receiver_id", sa.String(36), nullable=False),
        sa.Column("receiver_name", sa.String(200), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("readiness_ref", sa.String(36)),
        sa.Column("value_record_ref", sa.String(36)),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("handoff_refs", postgresql.JSONB(), nullable=False),
        sa.Column("stop_result_ref", sa.String(36)),
        sa.Column("open_items_receipt_ref", sa.String(36)),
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
    for table in (
        "command",
        "scene_exit",
        "scene_review",
        "scene_roadmap",
        "scene_score",
        "scene_evidence",
        "planning_scene",
        "service_request",
    ):
        op.drop_table(table, schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}"')
