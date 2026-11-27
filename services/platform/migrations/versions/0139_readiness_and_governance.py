import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0139_readiness_and_governance"
down_revision = "0138_longtail_retail_domains"
branch_labels = None
depends_on = None


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def _enable_rls(schema: str, tables: tuple[str, ...]) -> None:
    predicate = (
        "environment_id=current_setting('senly.environment_id',true) AND "
        "organization_id=current_setting('senly.organization_id',true)"
    )
    for table in tables:
        op.execute(sa.text(f"ALTER TABLE {schema}.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {schema}.{table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON {schema}.{table} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def upgrade() -> None:
    op.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "readiness"'))
    op.create_table(
        "use_case",
        *_scope_columns(),
        sa.Column("use_case_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opportunity_id", sa.String(36), nullable=False),
        sa.Column("scene_code", sa.String(64), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PendingDiagnosis"),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("readiness_ref", sa.String(36), nullable=True),
        sa.Column("decision_ref", sa.String(36), nullable=True),
        sa.Column("exit_request_ref", sa.String(36), nullable=True),
        sa.CheckConstraint("version > 0", name="use_case_version_positive"),
        sa.CheckConstraint(
            "status IN ('PendingDiagnosis','PendingVerification','Admitted','Piloting',"
            "'Operating','Paused','Exiting','Exited')",
            name="use_case_status_check",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "use_case_id", name="readiness_use_case_identity"
        ),
        schema="readiness",
    )
    op.create_index(
        "readiness_use_case_opportunity_idx",
        "use_case",
        ["environment_id", "organization_id", "opportunity_id"],
        schema="readiness",
    )
    op.create_table(
        "readiness_record",
        *_scope_columns(),
        sa.Column("readiness_id", sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("use_case_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("evidence_ref", sa.String(36), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False, server_default="PENDING_EVIDENCE"),
        sa.Column("decision_ref", sa.String(36), nullable=True),
        sa.Column("effective", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scope_version_label", sa.String(200), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("exit_request_ref", sa.String(36), nullable=True),
        sa.CheckConstraint("version > 0", name="readiness_record_version_positive"),
        sa.CheckConstraint("revision > 0", name="readiness_record_revision_positive"),
        sa.CheckConstraint(
            "decision IN ('PENDING_EVIDENCE','PENDING_REVIEW','APPROVED','REJECTED')",
            name="readiness_record_decision_check",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "readiness_id",
            name="readiness_record_identity",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "use_case_id",
            "revision",
            name="readiness_record_use_case_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "use_case_id"],
            [
                "readiness.use_case.environment_id",
                "readiness.use_case.organization_id",
                "readiness.use_case.use_case_id",
            ],
            name="readiness_record_use_case_fk",
        ),
        schema="readiness",
    )
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX uq_readiness_single_effective "
            "ON readiness.readiness_record (environment_id, organization_id, use_case_id) "
            "WHERE effective = true"
        )
    )
    op.create_table(
        "resource_decision",
        *_scope_columns(),
        sa.Column("decision_id", sa.String(36), nullable=False),
        sa.Column("use_case_id", sa.String(36), nullable=False),
        sa.Column("affected_use_case_ids", postgresql.JSONB(), nullable=False),
        sa.Column("decision_type", sa.String(64), nullable=False),
        sa.Column("allocation_summary", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=False),
        sa.Column("decided_by", sa.String(36), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "decision_id",
            name="readiness_resource_decision_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "use_case_id"],
            [
                "readiness.use_case.environment_id",
                "readiness.use_case.organization_id",
                "readiness.use_case.use_case_id",
            ],
            name="readiness_resource_decision_use_case_fk",
        ),
        schema="readiness",
    )
    op.create_table(
        "command",
        *_scope_columns(),
        sa.Column("command_id", sa.String(36), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
            name="readiness_command_idempotency",
        ),
        schema="readiness",
    )
    _enable_rls("readiness", ("use_case", "readiness_record", "resource_decision", "command"))


def downgrade() -> None:
    op.drop_table("command", schema="readiness")
    op.drop_table("resource_decision", schema="readiness")
    op.drop_index(
        "uq_readiness_single_effective",
        table_name="readiness_record",
        schema="readiness",
    )
    op.drop_table("readiness_record", schema="readiness")
    op.drop_index(
        "readiness_use_case_opportunity_idx",
        table_name="use_case",
        schema="readiness",
    )
    op.drop_table("use_case", schema="readiness")
    op.execute(sa.text('DROP SCHEMA IF EXISTS "readiness"'))
