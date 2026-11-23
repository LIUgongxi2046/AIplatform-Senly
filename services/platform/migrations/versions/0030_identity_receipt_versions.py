import sqlalchemy as sa
from alembic import op

revision = "0030_identity_receipt_versions"
down_revision = "0029_identity_access_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE identity.effect_receipt DISABLE TRIGGER effect_receipt_immutable")
    op.execute(
        sa.text(
            "CREATE TABLE identity.effect_receipt_legacy AS "
            "SELECT receipt_id,environment_id,organization_id,grant_id,consumer_ref,"
            "policy_version,state,enforced_at,verification_ref,audit_event_id,error,recorded_at,"
            "now() AS preserved_at FROM identity.effect_receipt"
        )
    )
    op.execute(
        "ALTER TABLE identity.effect_receipt_legacy ADD CONSTRAINT effect_receipt_legacy_pkey "
        "PRIMARY KEY (receipt_id)"
    )
    op.execute(
        "ALTER TABLE identity.effect_receipt_legacy ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "ALTER TABLE identity.effect_receipt_legacy FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        "CREATE POLICY identity_scope ON identity.effect_receipt_legacy "
        "USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid) "
        "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid)"
    )
    op.execute(
        "CREATE TRIGGER effect_receipt_legacy_immutable "
        "BEFORE UPDATE OR DELETE ON identity.effect_receipt_legacy "
        "FOR EACH ROW EXECUTE FUNCTION identity.reject_management_mutation()"
    )
    op.add_column(
        "effect_receipt",
        sa.Column("receipt_version", sa.BigInteger(), nullable=False, server_default="1"),
        schema="identity",
    )
    op.add_column(
        "effect_receipt",
        sa.Column("supersedes_receipt_id", sa.Uuid(), nullable=True),
        schema="identity",
    )
    op.drop_constraint(
        "effect_receipt_consumer", "effect_receipt", schema="identity", type_="unique"
    )
    op.drop_constraint("effect_receipt_state", "effect_receipt", schema="identity", type_="check")
    op.alter_column(
        "effect_receipt",
        "enforced_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
        schema="identity",
    )
    op.create_unique_constraint(
        "effect_receipt_identity",
        "effect_receipt",
        ["environment_id", "organization_id", "grant_id", "receipt_id"],
        schema="identity",
    )
    op.create_unique_constraint(
        "effect_receipt_consumer_version",
        "effect_receipt",
        [
            "environment_id",
            "organization_id",
            "grant_id",
            "consumer_ref",
            "policy_version",
            "receipt_version",
        ],
        schema="identity",
    )
    op.create_foreign_key(
        "effect_receipt_supersedes",
        "effect_receipt",
        "effect_receipt",
        ["environment_id", "organization_id", "grant_id", "supersedes_receipt_id"],
        ["environment_id", "organization_id", "grant_id", "receipt_id"],
        source_schema="identity",
        referent_schema="identity",
    )
    op.create_check_constraint(
        "effect_receipt_version",
        "effect_receipt",
        "receipt_version>0",
        schema="identity",
    )
    op.create_check_constraint(
        "effect_receipt_state",
        "effect_receipt",
        "state IN ('Pending','Applied','Failed','Unknown')",
        schema="identity",
    )
    op.execute(
        sa.text(
            "UPDATE identity.effect_receipt SET receipt_version=1, "
            "enforced_at=CASE WHEN state IN ('Pending','Unknown') THEN NULL ELSE enforced_at END"
        )
    )
    op.execute(
        sa.text(
            "ALTER TABLE identity.effect_receipt ADD CONSTRAINT effect_receipt_state_evidence "
            "CHECK ((state IN ('Pending','Unknown') AND enforced_at IS NULL) "
            "OR (state='Applied' AND enforced_at IS NOT NULL "
            "AND verification_ref IS NOT NULL AND error IS NULL) "
            "OR (state='Failed' AND error IS NOT NULL))"
        )
    )
    op.execute(
        sa.text(
            "ALTER TABLE identity.effect_receipt ADD CONSTRAINT effect_receipt_sequence "
            "CHECK (supersedes_receipt_id IS NULL OR supersedes_receipt_id<>receipt_id)"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.verify_receipt_sequence() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ "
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
            "END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        "CREATE TRIGGER effect_receipt_sequence BEFORE INSERT ON identity.effect_receipt "
        "FOR EACH ROW EXECUTE FUNCTION identity.verify_receipt_sequence()"
    )
    op.execute("ALTER TABLE identity.effect_receipt ENABLE TRIGGER effect_receipt_immutable")


def downgrade() -> None:
    raise RuntimeError("身份授权回执版本不允许自动降级")
