import sqlalchemy as sa
from alembic import op

revision = "0043_knowledge_permission_draft"
down_revision = "0042_fulfillment_domain"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "permission_draft",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("base_revision", sa.BigInteger(), nullable=False),
        sa.Column("organization_scope", sa.String(256), nullable=False),
        sa.Column("allowed_roles", sa.String(512), nullable=False),
        sa.Column("source_file", sa.String(256), nullable=False),
        sa.Column("license", sa.String(256), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("search_enabled", sa.Boolean(), nullable=False),
        sa.Column("download_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_doc_id", sa.Uuid()),
        sa.Column("applied_revision", sa.BigInteger()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "doc_id"),
        sa.CheckConstraint("base_revision>0", name="permission_draft_revision"),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until>valid_from",
            name="permission_draft_validity",
        ),
        schema="knowledge",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    op.execute(sa.text("ALTER TABLE knowledge.permission_draft ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE knowledge.permission_draft FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            "CREATE POLICY scoped_access ON knowledge.permission_draft "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
    )


def downgrade() -> None:
    raise RuntimeError("知识权限草稿记录不允许自动降级")
