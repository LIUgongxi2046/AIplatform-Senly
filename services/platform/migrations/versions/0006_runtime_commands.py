import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_runtime_commands"
down_revision = "0005_runtime_cursor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation_id", "client_key"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("length(operation_id) >= 1", name="command_operation_id"),
        sa.CheckConstraint("length(client_key) >= 1", name="command_client_key"),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="command_request_hash"),
        schema="runtime",
    )
    op.execute(sa.text("ALTER TABLE runtime.command ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE runtime.command FORCE ROW LEVEL SECURITY"))
    scope = (
        "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
        "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
    )
    op.execute(
        sa.text(
            f"CREATE POLICY runtime_scope ON runtime.command USING ({scope}) WITH CHECK ({scope})"
        )
    )


def downgrade() -> None:
    op.drop_table("command", schema="runtime")
