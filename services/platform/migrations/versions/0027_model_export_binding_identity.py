from alembic import op

revision = "0027_export_binding_identity"
down_revision = "0026_model_export_run_binding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "job_run_step_identity",
        "job",
        ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
        schema="runtime",
    )
    op.create_unique_constraint(
        "export_job_run_identity",
        "export_job",
        ["environment_id", "organization_id", "export_id", "run_id", "job_id"],
        schema="model_gateway",
    )
    op.drop_constraint("export_binding_export", "export_binding", schema="model_gateway")
    op.create_foreign_key(
        "export_binding_export",
        "export_binding",
        "export_job",
        ["environment_id", "organization_id", "export_id", "run_id", "job_id"],
        ["environment_id", "organization_id", "export_id", "run_id", "job_id"],
        source_schema="model_gateway",
        referent_schema="model_gateway",
    )
    op.drop_constraint("export_binding_job", "export_binding", schema="model_gateway")
    op.create_foreign_key(
        "export_binding_job",
        "export_binding",
        "job",
        ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
        ["environment_id", "organization_id", "run_id", "step_id", "job_id"],
        source_schema="model_gateway",
        referent_schema="runtime",
    )


def downgrade() -> None:
    raise RuntimeError("模型导出原记录绑定不允许自动降级")
