import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0045_conversation_domain"
down_revision = "0044_tooling_domain"
branch_labels = None
depends_on = None

SCHEMA = "conversation"

SCOPED_TABLES = (
    "thread",
    "message",
    "retrieval",
    "reference",
    "feedback",
    "handoff",
    "command",
)


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    op.create_table(
        "thread",
        *scope_columns(),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("capability", sa.String(128), nullable=False),
        sa.Column("application_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_retrieval_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "thread_id"),
        sa.CheckConstraint("length(title)>0", name="thread_title"),
        sa.CheckConstraint("length(capability)>0", name="thread_capability"),
        sa.CheckConstraint(
            "application_version<>''", name="thread_application_version"
        ),
        sa.CheckConstraint("status IN ('Active','Archived')", name="thread_status"),
        sa.CheckConstraint("message_count>=0", name="thread_message_count"),
        sa.CheckConstraint("version>0", name="thread_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "message",
        *scope_columns(),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("retrieval_id", sa.Uuid()),
        sa.Column("citations", postgresql.JSONB(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "message_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "thread_id",
            "ordinal",
            name="message_ordinal",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "thread_id"],
            [
                f"{SCHEMA}.thread.environment_id",
                f"{SCHEMA}.thread.organization_id",
                f"{SCHEMA}.thread.thread_id",
            ],
            name="message_thread",
        ),
        sa.CheckConstraint("ordinal>=0", name="message_ordinal_value"),
        sa.CheckConstraint("role IN ('User','Assistant')", name="message_role"),
        sa.CheckConstraint(
            "status IN ('Completed','NoEvidence','Interrupted')",
            name="message_status",
        ),
        sa.CheckConstraint("version>0", name="message_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "retrieval",
        *scope_columns(),
        sa.Column("retrieval_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid()),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("answer", sa.Text()),
        sa.Column("evidence_sufficient", sa.Boolean(), nullable=False),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Uuid()),
        sa.Column("requested_version", sa.BigInteger()),
        sa.Column("profile_version", sa.String(100), nullable=False),
        sa.Column("citations", postgresql.JSONB(), nullable=False),
        sa.Column("results", postgresql.JSONB(), nullable=False),
        sa.Column("steps", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "retrieval_id"),
        sa.CheckConstraint("length(question)>0", name="retrieval_question"),
        sa.CheckConstraint(
            "status IN ('Waiting','Completed','NoEvidence','AccessDenied',"
            "'Conflict','Cancelled','Failed')",
            name="retrieval_status",
        ),
        sa.CheckConstraint("top_k>=1 AND top_k<=10", name="retrieval_top_k"),
        sa.CheckConstraint("version>0", name="retrieval_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "reference",
        *scope_columns(),
        sa.Column("reference_id", sa.Uuid(), nullable=False),
        sa.Column("retrieval_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_version", sa.BigInteger(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("section_path", postgresql.JSONB(), nullable=False),
        sa.Column("locator", postgresql.JSONB(), nullable=False),
        sa.Column("locator_label", sa.String(256), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("source_ref", sa.String(512), nullable=False),
        sa.Column("acl_version", sa.BigInteger(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "reference_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "retrieval_id"],
            [
                f"{SCHEMA}.retrieval.environment_id",
                f"{SCHEMA}.retrieval.organization_id",
                f"{SCHEMA}.retrieval.retrieval_id",
            ],
            name="reference_retrieval",
        ),
        sa.CheckConstraint("doc_version>0", name="reference_doc_version"),
        sa.CheckConstraint("acl_version>0", name="reference_acl_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "feedback",
        *scope_columns(),
        sa.Column("feedback_id", sa.Uuid(), nullable=False),
        sa.Column("retrieval_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("closed_by", sa.Uuid()),
        sa.Column("close_reason", sa.String(2000)),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "feedback_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "principal_id",
            "message_id",
            name="feedback_message",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "retrieval_id"],
            [
                f"{SCHEMA}.retrieval.environment_id",
                f"{SCHEMA}.retrieval.organization_id",
                f"{SCHEMA}.retrieval.retrieval_id",
            ],
            name="feedback_retrieval",
        ),
        sa.CheckConstraint(
            "decision IN ('Adopted','NotAdopted')", name="feedback_decision"
        ),
        sa.CheckConstraint("status IN ('Open','Closed')", name="feedback_status"),
        sa.CheckConstraint("version>0", name="feedback_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "handoff",
        *scope_columns(),
        sa.Column("handoff_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("retrieval_id", sa.Uuid(), nullable=False),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_name", sa.String(128), nullable=False),
        sa.Column("receiver_role", sa.String(128), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("returned_at", sa.DateTime(timezone=True)),
        sa.Column("decision_reason", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "handoff_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "retrieval_id"],
            [
                f"{SCHEMA}.retrieval.environment_id",
                f"{SCHEMA}.retrieval.organization_id",
                f"{SCHEMA}.retrieval.retrieval_id",
            ],
            name="handoff_retrieval",
        ),
        sa.CheckConstraint("length(reason)>0", name="handoff_reason"),
        sa.CheckConstraint(
            "status IN ('AwaitingReceipt','Accepted','Returned','Completed','Cancelled')",
            name="handoff_status",
        ),
        sa.CheckConstraint("version>0", name="handoff_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.CHAR(64), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id",
            "organization_id",
            "principal_id",
            "operation",
            "idempotency_key",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "thread_history",
        "thread",
        ["environment_id", "organization_id", "principal_id", "updated_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "retrieval_history",
        "retrieval",
        ["environment_id", "organization_id", "principal_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "handoff_inbox",
        "handoff",
        ["environment_id", "organization_id", "receiver_id", "status", "updated_at"],
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in SCOPED_TABLES:
        op.execute(sa.text(f"ALTER TABLE conversation.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE conversation.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON conversation.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def downgrade() -> None:
    raise RuntimeError("会话、检索、引用与转交记录不允许自动降级")
