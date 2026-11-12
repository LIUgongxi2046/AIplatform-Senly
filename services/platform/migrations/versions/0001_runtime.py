import sqlalchemy as sa
from alembic import op

revision = "0001_runtime"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("runtime"))
    op.create_table(
        "run",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("initiator_id", sa.Uuid(), nullable=False),
        sa.Column("executor_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "run_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "initiator_id",
            "application_id",
            "client_key",
            name="run_client_key",
        ),
        sa.CheckConstraint("version > 0", name="run_positive_version"),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="run_request_digest"),
        sa.CheckConstraint(
            "status IN ('Created','Running','WaitingHuman','WaitingDevice','Unknown',"
            "'Succeeded','Failed','Rejected','Expired','Cancelled')",
            name="run_status",
        ),
        sa.CheckConstraint(
            "(status IN ('Succeeded','Failed','Rejected','Expired','Cancelled')) "
            "= (finished_at IS NOT NULL)",
            name="run_terminal_time",
        ),
        schema="runtime",
    )
    op.create_index(
        "run_owner_time",
        "run",
        ["environment_id", "organization_id", "initiator_id", "created_at", "run_id"],
        schema="runtime",
    )
    op.create_table(
        "step",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("node_key", sa.String(128), nullable=False),
        sa.Column("activation_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("result_ref", sa.Uuid()),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "step_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", "step_id", name="step_run_identity"
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "node_key",
            "activation_no",
            name="step_node_activation",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("activation_no >= 0", name="step_activation_nonnegative"),
        sa.CheckConstraint("version > 0", name="step_positive_version"),
        sa.CheckConstraint(
            "status IN ('Ready','Running','Waiting','Succeeded','Failed','Skipped','Cancelled')",
            name="step_status",
        ),
        schema="runtime",
    )
    op.create_table(
        "job",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("queue", sa.String(32), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_owner", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("fence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(24), nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "job_id", name="job_scope"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "step_id", "queue", name="job_step_queue"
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
        sa.CheckConstraint("fence >= 0", name="job_fence_nonnegative"),
        sa.CheckConstraint(
            "status IN ('Ready','Leased','Completed','Failed','Cancelled')", name="job_status"
        ),
        sa.CheckConstraint(
            "(status = 'Leased') = (lease_owner IS NOT NULL AND lease_until IS NOT NULL)",
            name="job_lease_state",
        ),
        schema="runtime",
    )
    op.create_index(
        "job_ready",
        "job",
        ["queue", "available_at", "job_id"],
        schema="runtime",
        postgresql_where=sa.text("status = 'Ready'"),
    )
    op.create_index(
        "job_lease",
        "job",
        ["lease_until"],
        schema="runtime",
        postgresql_where=sa.text("status = 'Leased'"),
    )
    op.create_table(
        "step_attempt",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("fence", sa.BigInteger(), nullable=False),
        sa.Column("lease_owner", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_ref", sa.Uuid()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "job_id", "fence"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.job_id"],
        ),
        sa.CheckConstraint("fence > 0", name="attempt_positive_fence"),
        sa.CheckConstraint(
            "status IN ('Running','Succeeded','Failed','Expired','Cancelled')",
            name="attempt_status",
        ),
        sa.CheckConstraint(
            "(status = 'Running') = (finished_at IS NULL)", name="attempt_terminal_time"
        ),
        schema="runtime",
    )
    op.create_table(
        "outbox",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("aggregate_id", sa.Uuid(), nullable=False),
        sa.Column("aggregate_version", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("payload_ref", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "aggregate_id",
            "aggregate_version",
            "event_type",
            name="outbox_aggregate_version",
        ),
        sa.CheckConstraint("aggregate_version > 0", name="outbox_positive_version"),
        schema="runtime",
    )
    op.create_index(
        "outbox_pending",
        "outbox",
        ["created_at", "event_id"],
        schema="runtime",
        postgresql_where=sa.text("delivered_at IS NULL"),
    )
    op.create_table(
        "inbox",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("consumer", sa.String(100), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column(
            "processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "consumer", "event_id"),
        schema="runtime",
    )


def downgrade() -> None:
    for name in ("inbox", "outbox", "step_attempt", "job", "step", "run"):
        op.drop_table(name, schema="runtime")
    op.execute(sa.schema.DropSchema("runtime"))
