import sqlalchemy as sa
from alembic import op

revision = "0033_receipt_sequence_security"
down_revision = "0032_receipt_structure_forward"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "CREATE OR REPLACE FUNCTION identity.verify_receipt_sequence() RETURNS trigger "
            "LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,identity AS $fn$ "
            "DECLARE predecessor identity.effect_receipt%ROWTYPE; "
            "BEGIN "
            "IF NEW.receipt_version=1 THEN "
            "IF NEW.supersedes_receipt_id IS NOT NULL THEN "
            "RAISE EXCEPTION '首个回执版本不能关联前驱'; "
            "END IF; RETURN NEW; END IF; "
            "IF NEW.supersedes_receipt_id IS NULL THEN "
            "RAISE EXCEPTION '后续回执版本必须关联前一版本'; "
            "END IF; "
            "SELECT * INTO predecessor FROM identity.effect_receipt "
            "WHERE environment_id=NEW.environment_id AND organization_id=NEW.organization_id "
            "AND grant_id=NEW.grant_id AND receipt_id=NEW.supersedes_receipt_id FOR UPDATE; "
            "IF NOT FOUND OR predecessor.consumer_ref<>NEW.consumer_ref "
            "OR predecessor.policy_version<>NEW.policy_version "
            "OR predecessor.receipt_version<>NEW.receipt_version-1 THEN "
            "RAISE EXCEPTION '回执版本必须紧接同一消费方与策略的前一版本'; "
            "END IF; RETURN NEW; END $fn$"
        )
    )
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='identity' AND p.proname='verify_receipt_sequence' AND p.prosecdef) "
            "THEN RAISE EXCEPTION '0033 需要回执版本校验函数以定义者权限执行'; END IF; "
            "END $$"
        )
    )


def downgrade() -> None:
    raise RuntimeError("身份授权回执版本校验权限不允许自动降级")
