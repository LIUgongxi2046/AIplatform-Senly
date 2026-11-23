from alembic import op

revision = "0130_evaluation_results"
down_revision = "0129_evaluation_run"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE quality.evaluation_result (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            evaluation_id uuid NOT NULL,
            result_ref uuid NOT NULL,
            report jsonb NOT NULL CHECK (jsonb_typeof(report)='object'),
            observations jsonb NOT NULL CHECK (jsonb_typeof(observations)='object'),
            PRIMARY KEY (environment_id,organization_id,evaluation_id),
            UNIQUE (environment_id,organization_id,result_ref),
            FOREIGN KEY (environment_id,organization_id,evaluation_id)
                REFERENCES quality.evaluation,
            FOREIGN KEY (environment_id,organization_id,result_ref)
                REFERENCES runtime.result
        );
        ALTER TABLE quality.evaluation_result ENABLE ROW LEVEL SECURITY;
        ALTER TABLE quality.evaluation_result FORCE ROW LEVEL SECURITY;
        CREATE POLICY evaluation_result_scope ON quality.evaluation_result USING (
            environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
            AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
        );
        CREATE TRIGGER evaluation_result_immutable
            BEFORE UPDATE OR DELETE ON quality.evaluation_result
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON quality.evaluation_result TO senly_c03_runtime;
            END IF;
        END $block$;
    """)


def downgrade() -> None:
    raise RuntimeError("评估结果不能自动删除")
