import sqlalchemy as sa
from alembic import op

revision = "0002_runtime_scope"
down_revision = "0001_runtime"
branch_labels = None
depends_on = None

TABLES = ("run", "step", "job", "step_attempt", "outbox", "inbox")
SCOPE = (
    "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
    "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
)


def upgrade() -> None:
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE runtime.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE runtime.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY runtime_scope ON runtime.{name} "
                f"USING ({SCOPE}) WITH CHECK ({SCOPE})"
            )
        )


def downgrade() -> None:
    for name in TABLES:
        op.execute(sa.text(f"DROP POLICY runtime_scope ON runtime.{name}"))
        op.execute(sa.text(f"ALTER TABLE runtime.{name} DISABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE runtime.{name} NO FORCE ROW LEVEL SECURITY"))
