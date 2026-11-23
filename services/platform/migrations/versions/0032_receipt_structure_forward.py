import sqlalchemy as sa
from alembic import op

revision = "0032_receipt_structure_forward"
down_revision = "0031_identity_receipt_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema='identity' AND table_name='effect_receipt' "
            "AND column_name='receipt_version') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已建立的 receipt_version 列'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema='identity' AND table_name='effect_receipt' "
            "AND column_name='supersedes_receipt_id') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已建立的 supersedes_receipt_id 列'; END IF; "
            "IF EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema='identity' AND table_name='effect_receipt' "
            "AND column_name='enforced_at' AND is_nullable='NO') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已将 enforced_at 改为可空'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname="
            "'effect_receipt_consumer_version') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已建立 effect_receipt_consumer_version'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname="
            "'effect_receipt_state_evidence') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已建立 effect_receipt_state_evidence'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname="
            "'effect_receipt_supersedes') THEN "
            "RAISE EXCEPTION '0032 需要 0030 已建立 effect_receipt_supersedes'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname="
            "'effect_receipt_audit') THEN "
            "RAISE EXCEPTION '0032 需要 0031 已建立 effect_receipt_audit'; END IF; "
            "END $$"
        )
    )
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='identity' AND table_name='effect_receipt_legacy') THEN "
            "CREATE TABLE identity.effect_receipt_legacy AS "
            "SELECT receipt_id,environment_id,organization_id,grant_id,consumer_ref,"
            "policy_version,state,enforced_at,verification_ref,audit_event_id,error,recorded_at,"
            "now() AS preserved_at FROM identity.effect_receipt; "
            "ALTER TABLE identity.effect_receipt_legacy ADD CONSTRAINT "
            "effect_receipt_legacy_pkey PRIMARY KEY (receipt_id); "
            "ALTER TABLE identity.effect_receipt_legacy ENABLE ROW LEVEL SECURITY; "
            "ALTER TABLE identity.effect_receipt_legacy FORCE ROW LEVEL SECURITY; "
            "CREATE POLICY identity_scope ON identity.effect_receipt_legacy "
            "USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid) "
            "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid); "
            "CREATE TRIGGER effect_receipt_legacy_immutable "
            "BEFORE UPDATE OR DELETE ON identity.effect_receipt_legacy "
            "FOR EACH ROW EXECUTE FUNCTION identity.reject_management_mutation(); "
            "END IF; END $$"
        )
    )
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='identity' AND p.proname='verify_receipt_sequence') THEN "
            "CREATE FUNCTION identity.verify_receipt_sequence() RETURNS trigger "
            "LANGUAGE plpgsql AS $fn$ "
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
            "END IF; RETURN NEW; END $fn$; "
            "END IF; END $$"
        )
    )
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='effect_receipt_sequence' "
            "AND tgrelid='identity.effect_receipt'::regclass) THEN "
            "CREATE TRIGGER effect_receipt_sequence BEFORE INSERT ON identity.effect_receipt "
            "FOR EACH ROW EXECUTE FUNCTION identity.verify_receipt_sequence(); "
            "END IF; END $$"
        )
    )
    op.execute(
        sa.text(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='effect_receipt_sequence' "
            "AND tgrelid='identity.effect_receipt'::regclass AND tgenabled='O') THEN "
            "RAISE EXCEPTION '0032 需要 effect_receipt_sequence 触发器处于启用状态'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='effect_receipt_legacy_immutable' "
            "AND tgrelid='identity.effect_receipt_legacy'::regclass) THEN "
            "RAISE EXCEPTION '0032 需要 effect_receipt_legacy 的不可改写触发器'; END IF; "
            "IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='identity' AND p.proname='verify_receipt_sequence' "
            "AND pg_get_functiondef(p.oid) LIKE '%receipt_version-1%') THEN "
            "RAISE EXCEPTION '0032 需要连续的版本校验函数定义'; END IF; "
            "END $$"
        )
    )


def downgrade() -> None:
    raise RuntimeError("身份授权回执结构不允许自动降级")
