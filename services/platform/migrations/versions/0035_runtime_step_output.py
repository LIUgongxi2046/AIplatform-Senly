import sqlalchemy as sa
from alembic import op

revision = "0035_runtime_step_output"
down_revision = "0034_assets_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("result_resource_type", "result", schema="runtime", type_="check")
    op.create_check_constraint(
        "result_resource_type",
        "result",
        "resource_type IN ('step','step_output','message','message_content',"
        "'reference','action','usage','audit')",
        schema="runtime",
    )
    op.create_check_constraint(
        "projection_resource_type",
        "resource_projection",
        "resource_type IN ('step','message','reference','action','usage','audit')",
        schema="runtime",
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION runtime.verify_step_output() RETURNS trigger "
            "LANGUAGE plpgsql SET search_path=pg_catalog,runtime AS $fn$ BEGIN "
            "IF NEW.resource_type='step_output' AND NOT EXISTS ("
            "SELECT 1 FROM runtime.step s WHERE s.environment_id=NEW.environment_id "
            "AND s.organization_id=NEW.organization_id AND s.run_id=NEW.run_id "
            "AND s.step_id=NEW.object_id) THEN "
            "RAISE EXCEPTION '步骤输出必须关联同一范围的原Run与Step'; "
            "END IF; RETURN NEW; END $fn$"
        )
    )
    op.execute(
        "CREATE TRIGGER result_step_output BEFORE INSERT ON runtime.result "
        "FOR EACH ROW EXECUTE FUNCTION runtime.verify_step_output()"
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION model_gateway.verify_export_result_binding() RETURNS trigger "
            "LANGUAGE plpgsql SET search_path=pg_catalog,model_gateway,runtime AS $fn$ BEGIN "
            "IF NEW.state='Ready' AND NEW.content IS NULL AND NOT EXISTS ("
            "SELECT 1 FROM model_gateway.export_binding b JOIN runtime.result r "
            "ON r.environment_id=b.environment_id AND r.organization_id=b.organization_id "
            "AND r.run_id=b.run_id AND r.object_id=b.step_id "
            "WHERE b.environment_id=NEW.environment_id "
            "AND b.organization_id=NEW.organization_id AND b.export_id=NEW.export_id "
            "AND b.run_id=NEW.run_id AND b.job_id=NEW.job_id "
            "AND r.result_ref::text=NEW.result_ref "
            "AND r.resource_type IN ('step_output','step') "
            "AND r.schema_id='urn:senly:lld:model-export:1.0.0#/$defs/ModelDirectoryExportResult' "
            "AND r.schema_version='1.0.0' "
            "AND r.content->>'export_id'=NEW.export_id::text "
            "AND r.content->>'step_id'=b.step_id::text "
            "AND r.content->>'job_id'=b.job_id::text) THEN "
            "RAISE EXCEPTION '模型导出结果必须关联原导出与Run、Step、Job'; "
            "END IF; RETURN NEW; END $fn$"
        )
    )
    op.execute(
        "CREATE TRIGGER export_result_binding BEFORE INSERT OR UPDATE "
        "ON model_gateway.export_job FOR EACH ROW "
        "EXECUTE FUNCTION model_gateway.verify_export_result_binding()"
    )


def downgrade() -> None:
    raise RuntimeError("步骤输出及历史结果不能自动降级")
