from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0026_model_export_run_binding"
down_revision = "0025_model_directory_versions"
branch_labels = None
depends_on = None


def scope_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.add_column(
        "directory_snapshot", sa.Column("scope_version", sa.BigInteger()), schema="model_gateway"
    )
    op.create_check_constraint(
        "directory_snapshot_scope_version",
        "directory_snapshot",
        "scope_version IS NULL OR scope_version > 0",
        schema="model_gateway",
    )
    op.create_unique_constraint(
        "job_run_identity",
        "job",
        ["environment_id", "organization_id", "run_id", "job_id"],
        schema="runtime",
    )
    op.create_table(
        "export_binding",
        *scope_columns(),
        sa.Column("export_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "export_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", name="export_binding_run_identity"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "export_id"],
            [
                "model_gateway.export_job.environment_id",
                "model_gateway.export_job.organization_id",
                "model_gateway.export_job.export_id",
            ],
            name="export_binding_export",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            name="export_binding_run",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
            name="export_binding_step",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "job_id"],
            [
                "runtime.job.environment_id",
                "runtime.job.organization_id",
                "runtime.job.run_id",
                "runtime.job.job_id",
            ],
            name="export_binding_job",
        ),
        schema="model_gateway",
    )
    op.drop_constraint("export_job_ready_fields", "export_job", schema="model_gateway")
    op.create_check_constraint(
        "export_job_ready_fields",
        "export_job",
        "state<>'Ready' OR (result_ref IS NOT NULL AND checksum IS NOT NULL "
        "AND error IS NULL AND (content IS NULL OR jsonb_typeof(content)='object'))",
        schema="model_gateway",
    )
    op.execute("ALTER TABLE model_gateway.export_binding ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_gateway.export_binding FORCE ROW LEVEL SECURITY")
    op.execute(
        sa.text(
            "CREATE POLICY model_gateway_scope ON model_gateway.export_binding USING ("
            "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
            "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
            "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')"
            "::uuid AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
            "::uuid)"
        )
    )
    op.execute(
        "CREATE TRIGGER export_binding_immutable BEFORE UPDATE OR DELETE ON "
        "model_gateway.export_binding FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
    )
    op.execute("DROP TRIGGER export_job_immutable ON model_gateway.export_job")
    op.execute(
        """
        CREATE FUNCTION model_gateway.guard_export_job() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Export job cannot be deleted';
            END IF;
            IF NEW.environment_id <> OLD.environment_id
                OR NEW.organization_id <> OLD.organization_id
                OR NEW.export_id <> OLD.export_id
                OR NEW.run_id <> OLD.run_id
                OR NEW.job_id <> OLD.job_id
                OR NEW.scope_snapshot_ref <> OLD.scope_snapshot_ref
                OR NEW.principal_id <> OLD.principal_id
                OR NEW.purpose <> OLD.purpose
                OR NEW.request_key <> OLD.request_key
                OR NEW.request_hash <> OLD.request_hash
                OR NEW.filters <> OLD.filters
                OR NEW.models <> OLD.models
                OR NEW.created_at <> OLD.created_at
                OR NEW.content IS DISTINCT FROM OLD.content
            THEN
                RAISE EXCEPTION 'Export job identity is immutable';
            END IF;
            IF OLD.state <> 'Pending' THEN
                RAISE EXCEPTION 'Export job state is final';
            END IF;
            IF NEW.state NOT IN ('Ready', 'Failed', 'Unknown') THEN
                RAISE EXCEPTION 'Export job transition is invalid';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER export_job_guard BEFORE UPDATE OR DELETE ON model_gateway.export_job "
        "FOR EACH ROW EXECUTE FUNCTION model_gateway.guard_export_job()"
    )


def downgrade() -> None:
    raise RuntimeError("模型导出原记录绑定不允许自动降级")
