import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0047_support_domain"
down_revision = "0046_training_domain"
branch_labels = None
depends_on = None

SCHEMA = "support"

SCOPED_TABLES = ("ticket", "ticket_event", "reply", "command")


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
    op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    op.create_table(
        "ticket",
        *identity_columns("ticket_id"),
        sa.Column("ticket_number", sa.String(40), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("member_name", sa.String(200), nullable=False),
        sa.Column("assignee_id", sa.String(36), nullable=False),
        sa.Column("assignee_name", sa.String(200), nullable=False),
        sa.Column("order_id", sa.String(64)),
        sa.Column("order_number", sa.String(64)),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("order_facts", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "ticket_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "ticket_number",
            name="ticket_number",
        ),
        sa.CheckConstraint("version>0", name="ticket_version"),
        sa.CheckConstraint(
            "status IN ('Processing','PendingReply','Completed','Pending',"
            "'CrossDepartment','AuthorizationPending','FinancePending')",
            name="ticket_status",
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "ticket_event",
        *scope_columns(),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("ticket_id", sa.String(36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "ticket_id",
            "sequence",
            name="ticket_event_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "ticket_id"],
            [
                f"{SCHEMA}.ticket.environment_id",
                f"{SCHEMA}.ticket.organization_id",
                f"{SCHEMA}.ticket.ticket_id",
            ],
            name="ticket_event_ticket",
        ),
        sa.CheckConstraint("sequence>0", name="ticket_event_sequence_value"),
        schema=SCHEMA,
    )
    op.create_table(
        "reply",
        *identity_columns("reply_id"),
        sa.Column("reply_number", sa.String(40), nullable=False),
        sa.Column("ticket_id", sa.String(36), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("facts", postgresql.JSONB(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("decision", sa.String(16)),
        sa.Column("review_reason", sa.Text()),
        sa.Column("channel_request_id", sa.String(64)),
        sa.Column("receipt", postgresql.JSONB()),
        sa.Column("receipt_state", sa.String(16)),
        sa.Column("confirmed_by", sa.String(36)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "reply_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "reply_number",
            name="reply_number",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "ticket_id"],
            [
                f"{SCHEMA}.ticket.environment_id",
                f"{SCHEMA}.ticket.organization_id",
                f"{SCHEMA}.ticket.ticket_id",
            ],
            name="reply_ticket",
        ),
        sa.CheckConstraint("state IN ('Draft','Sent')", name="reply_state"),
        sa.CheckConstraint(
            "decision IN ('approved','returned','deferred')", name="reply_decision"
        ),
        sa.CheckConstraint(
            "receipt_state IN ('Pending','Received','Unknown')",
            name="reply_receipt_state",
        ),
        sa.CheckConstraint("version>0", name="reply_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ticket_scope",
        "ticket",
        ["environment_id", "organization_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ticket_event_ticket_index",
        "ticket_event",
        ["environment_id", "organization_id", "ticket_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "reply_ticket_index",
        "reply",
        ["environment_id", "organization_id", "ticket_id", "state"],
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=current_setting('senly.environment_id',true) AND "
        "organization_id=current_setting('senly.organization_id',true)"
    )
    for name in SCOPED_TABLES:
        op.execute(sa.text(f"ALTER TABLE support.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE support.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON support.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def downgrade() -> None:
    raise RuntimeError("客服工单、事件与回复记录不允许自动降级")
