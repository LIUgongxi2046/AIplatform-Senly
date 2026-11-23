from alembic import op

revision = "0109_verification_worker_roles"
down_revision = "0108_model_review_privileges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr07_gateway') THEN
            GRANT UPDATE (fence) ON runtime.job TO senly_fr07_gateway;
            GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
                ON runtime.step_attempt TO senly_fr07_gateway;
            GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_fr07_gateway;
            GRANT UPDATE (status, version, document, resolved_at)
                ON runtime.wait TO senly_fr07_gateway;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("模型验证执行资格授权不能自动降级")
