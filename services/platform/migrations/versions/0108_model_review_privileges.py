from alembic import op

revision = "0108_model_review_privileges"
down_revision = "0107_rule_validation_result"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr07_gateway') THEN
            GRANT SELECT, INSERT ON model_gateway.verification_review TO senly_fr07_gateway;
            REVOKE UPDATE, DELETE ON model_gateway.verification_review FROM senly_fr07_gateway;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("模型验证人工复核授权不能自动降级")
