import sqlalchemy as sa
from alembic import op

revision = "0005_runtime_cursor"
down_revision = "0004_runtime_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stream_cursor",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("cursor", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "run_id", "cursor"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("sequence >= 0", name="stream_cursor_sequence"),
        schema="runtime",
    )
    op.create_index("stream_cursor_expiry", "stream_cursor", ["expires_at"], schema="runtime")
    op.execute(sa.text("ALTER TABLE runtime.stream_cursor ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE runtime.stream_cursor FORCE ROW LEVEL SECURITY"))
    scope = (
        "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
        "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
    )
    op.execute(
        sa.text(
            "CREATE POLICY runtime_scope ON runtime.stream_cursor "
            f"USING ({scope}) WITH CHECK ({scope})"
        )
    )


def downgrade() -> None:
    op.drop_table("stream_cursor", schema="runtime")
