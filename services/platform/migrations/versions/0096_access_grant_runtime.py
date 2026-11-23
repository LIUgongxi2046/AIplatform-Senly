from alembic import op

revision = "0096_access_grant_runtime"
down_revision = "0095_knowledge_cleanup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_tooling') THEN
                GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.step_attempt,
                    runtime.wait, runtime.stream_head, runtime.resource_projection,
                    runtime.result TO senly_tooling;
                GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head,
                    runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
                    runtime.result, runtime.checkpoint TO senly_tooling;
                GRANT UPDATE (status, version, finished_at) ON runtime.run TO senly_tooling;
                GRANT UPDATE (status, version) ON runtime.step TO senly_tooling;
                GRANT UPDATE (status, available_at) ON runtime.job TO senly_tooling;
                GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_tooling;
                GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection
                    TO senly_tooling;
            END IF;
        END
        $block$
    """)


def downgrade() -> None:
    raise RuntimeError("访问授权核查任务权限不允许自动降级")
