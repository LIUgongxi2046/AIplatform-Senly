from alembic import op

revision = "0122_workflow_tool_observation"
down_revision = "0121_workflow_model_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.workflow_tool_observation (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step_id uuid NOT NULL,
            iteration int NOT NULL CHECK (iteration > 0),
            observation_id uuid NOT NULL,
            call_id uuid NOT NULL,
            tool_id text NOT NULL,
            arguments jsonb NOT NULL CHECK (jsonb_typeof(arguments) = 'object'),
            result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            PRIMARY KEY(environment_id,organization_id,run_id,step_id,iteration),
            UNIQUE(environment_id,organization_id,observation_id),
            FOREIGN KEY(environment_id,organization_id,run_id,step_id)
                REFERENCES runtime.step(environment_id,organization_id,run_id,step_id),
            FOREIGN KEY(environment_id,organization_id,call_id)
                REFERENCES metering.model_call(environment_id,organization_id,call_id)
        );
        ALTER TABLE runtime.workflow_tool_observation ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.workflow_tool_observation FORCE ROW LEVEL SECURITY;
        CREATE POLICY workflow_tool_observation_scope ON runtime.workflow_tool_observation
            USING (
                environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
            );
        REVOKE ALL ON runtime.workflow_tool_observation FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON runtime.workflow_tool_observation TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("含有原工作流工具观察记录的迁移不能自动降级")
