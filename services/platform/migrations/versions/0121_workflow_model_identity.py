from alembic import op

revision = "0121_workflow_model_identity"
down_revision = "0120_application_workflow_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.workflow_model_identity (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            run_id uuid NOT NULL,
            document jsonb NOT NULL CHECK (jsonb_typeof(document)='object'),
            PRIMARY KEY(environment_id,organization_id,run_id),
            FOREIGN KEY(environment_id,organization_id,run_id)
                REFERENCES runtime.run(environment_id,organization_id,run_id) ON DELETE CASCADE
        );
        ALTER TABLE runtime.workflow_model_identity ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.workflow_model_identity FORCE ROW LEVEL SECURITY;
        CREATE POLICY workflow_model_identity_scope ON runtime.workflow_model_identity
            USING (
                environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid
            );
        REVOKE ALL ON runtime.workflow_model_identity FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON runtime.workflow_model_identity TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("含有原工作流模型授权记录的迁移不能自动降级")
