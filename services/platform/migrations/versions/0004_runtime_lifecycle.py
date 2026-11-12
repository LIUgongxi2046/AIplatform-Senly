import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_runtime_lifecycle"
down_revision = "0003_runtime_results"
branch_labels = None
depends_on = None

TABLES = ("wait", "checkpoint", "late_evidence")
SCOPE = (
    "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
    "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
)


def upgrade() -> None:
    for name in ("session_id", "parent_run_id", "resumed_from_run_id"):
        op.add_column("run", sa.Column(name, sa.Uuid()), schema="runtime")
    op.add_column("run", sa.Column("purpose", sa.String(128)), schema="runtime")
    for name in ("input", "business_state", "admission"):
        op.add_column("run", sa.Column(name, JSONB()), schema="runtime")
    for name in ("metering_state", "audit_state"):
        op.add_column(
            "run",
            sa.Column(name, sa.String(24), nullable=False, server_default="Pending"),
            schema="runtime",
        )
    op.create_check_constraint(
        "run_metering_state",
        "run",
        "metering_state IN ('NotApplicable','Pending','Unknown','Reconciled')",
        schema="runtime",
    )
    op.create_check_constraint(
        "run_audit_state", "run", "audit_state IN ('Pending','Complete','Gap')", schema="runtime"
    )
    for name in ("parent_run_id", "resumed_from_run_id"):
        op.create_foreign_key(
            "run_" + name,
            "run",
            "run",
            ["environment_id", "organization_id", name],
            ["environment_id", "organization_id", "run_id"],
            source_schema="runtime",
            referent_schema="runtime",
        )
        op.create_check_constraint(
            "run_" + name + "_distinct",
            "run",
            name + " IS NULL OR " + name + " <> run_id",
            schema="runtime",
        )
    op.create_table(
        "wait",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("wait_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("decision_key", sa.String(128)),
        sa.Column("decision_hash", sa.CHAR(64)),
        sa.Column("decision_ref", sa.Uuid()),
        sa.Column("decision_document", JSONB()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "wait_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
        ),
        sa.CheckConstraint("version > 0", name="wait_positive_version"),
        sa.CheckConstraint(
            "kind IN ('HUMAN','DEVICE','EXTERNAL_RESULT','UNKNOWN_WRITE')", name="wait_kind"
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Resolved','Rejected','Expired','Cancelled')", name="wait_status"
        ),
        sa.CheckConstraint(
            "(decision_key IS NULL) = (decision_hash IS NULL)", name="wait_decision_identity"
        ),
        sa.CheckConstraint(
            "decision_key IS NULL OR length(decision_key) >= 1", name="wait_decision_key"
        ),
        sa.CheckConstraint(
            "decision_hash IS NULL OR decision_hash ~ '^[a-f0-9]{64}$'", name="wait_decision_hash"
        ),
        schema="runtime",
    )
    op.create_index(
        "wait_run_status",
        "wait",
        ["environment_id", "organization_id", "run_id", "status"],
        schema="runtime",
    )
    op.create_table(
        "checkpoint",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "run_id", "step_id", "version"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
        ),
        sa.CheckConstraint("version > 0", name="checkpoint_positive_version"),
        schema="runtime",
    )
    op.create_table(
        "late_evidence",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
        ),
        schema="runtime",
    )
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE runtime.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE runtime.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY runtime_scope ON runtime.{name} "
                f"USING ({SCOPE}) WITH CHECK ({SCOPE})"
            )
        )
    for name in ("checkpoint", "late_evidence"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON runtime.{name} "
                "FOR EACH ROW EXECUTE FUNCTION runtime.prevent_immutable_change()"
            )
        )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="runtime")
    for name in ("parent_run_id", "resumed_from_run_id"):
        op.drop_constraint("run_" + name, "run", schema="runtime", type_="foreignkey")
        op.drop_constraint("run_" + name + "_distinct", "run", schema="runtime", type_="check")
    for name in ("run_metering_state", "run_audit_state"):
        op.drop_constraint(name, "run", schema="runtime", type_="check")
    for name in (
        "audit_state",
        "metering_state",
        "admission",
        "business_state",
        "input",
        "purpose",
        "resumed_from_run_id",
        "parent_run_id",
        "session_id",
    ):
        op.drop_column("run", name, schema="runtime")
