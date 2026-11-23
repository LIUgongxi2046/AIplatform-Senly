from alembic import op

revision = "0097_access_grant_worker"
down_revision = "0096_access_grant_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_tooling') THEN
                GRANT UPDATE (result_ref) ON runtime.step TO senly_tooling;
                GRANT UPDATE (lease_owner, lease_until, fence) ON runtime.job TO senly_tooling;
                GRANT UPDATE (status) ON runtime.wait TO senly_tooling;
                GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
                    ON runtime.step_attempt TO senly_tooling;
                GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_tooling;
            END IF;
        END
        $block$
    """)


def downgrade() -> None:
    raise RuntimeError("访问授权核查 Worker 权限不允许自动降级")
