from alembic import op

revision = "0124_workflow_session_variables"
down_revision = "0123_workflow_call_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.workflow_session_variables (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            session_id uuid NOT NULL,
            initiator_id uuid NOT NULL,
            executor_id uuid NOT NULL,
            purpose varchar(128) NOT NULL,
            version bigint NOT NULL CHECK (version > 0),
            variables jsonb NOT NULL CHECK (jsonb_typeof(variables) = 'object'),
            created_by uuid GENERATED ALWAYS AS (initiator_id) STORED,
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            PRIMARY KEY (
                environment_id, organization_id, application_id, session_id,
                initiator_id, executor_id, purpose
            )
        );
        CREATE TABLE runtime.workflow_session_snapshot (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            run_id uuid NOT NULL,
            version bigint NOT NULL CHECK (version >= 0),
            variables jsonb NOT NULL CHECK (jsonb_typeof(variables) = 'object'),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            PRIMARY KEY (environment_id, organization_id, run_id),
            FOREIGN KEY (environment_id, organization_id, run_id)
                REFERENCES runtime.run (environment_id, organization_id, run_id)
        );
        ALTER TABLE runtime.workflow_session_variables ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.workflow_session_variables FORCE ROW LEVEL SECURITY;
        ALTER TABLE runtime.workflow_session_snapshot ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.workflow_session_snapshot FORCE ROW LEVEL SECURITY;
        CREATE POLICY workflow_session_variables_scope ON runtime.workflow_session_variables
            USING (
                environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
                AND organization_id =
                    NULLIF(current_setting('senly.organization_id', true), '')::uuid
            );
        CREATE POLICY workflow_session_snapshot_scope ON runtime.workflow_session_snapshot
            USING (
                environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
                AND organization_id =
                    NULLIF(current_setting('senly.organization_id', true), '')::uuid
            );
        REVOKE ALL ON runtime.workflow_session_variables, runtime.workflow_session_snapshot
            FROM PUBLIC;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON runtime.workflow_session_variables,
                    runtime.workflow_session_snapshot TO senly_c03_runtime;
                GRANT UPDATE (version, variables, updated_at) ON runtime.workflow_session_variables,
                    runtime.workflow_session_snapshot TO senly_c03_runtime;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("含会话变量的迁移不能自动降级")
