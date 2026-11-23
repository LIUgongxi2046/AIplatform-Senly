from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision = "0034_assets_delivery"
down_revision = "0033_receipt_sequence_security"
branch_labels = None
depends_on = None


def scope_columns() -> list[sa.Column[UUID]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "delivery",
        *scope_columns(),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("origin_kind", sa.String(32), nullable=False),
        sa.Column("origin_resource_id", sa.Uuid(), nullable=False),
        sa.Column("origin_revision", sa.BigInteger(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_version", sa.BigInteger(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("result_state", sa.String(24), nullable=False),
        sa.Column("source_receipt_ref", sa.String(1024)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("received_by", sa.Uuid()),
        sa.Column("decision_ref", sa.Uuid()),
        sa.Column("evidence_refs", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("reason", sa.String(2000)),
        sa.Column("result_ref", sa.String(1024)),
        sa.Column("error", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "delivery_id"),
        sa.CheckConstraint(
            "origin_kind IN ('SKILL','CONTEXT_PROFILE','ARTIFACT')", name="delivery_origin_kind"
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Delivered','Received','Rejected','Failed','Unknown')",
            name="delivery_status",
        ),
        sa.CheckConstraint("result_state IN ('Known','Unknown')", name="delivery_result_state"),
        sa.CheckConstraint(
            "origin_revision>0 AND artifact_version>0 AND version>0", name="delivery_versions"
        ),
        sa.CheckConstraint("length(purpose)>0", name="delivery_purpose"),
        schema="assets",
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION assets.protect_delivery() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '交付记录不能删除'; END IF; "
            "IF NEW.status NOT IN ('Received','Rejected','Unknown') THEN "
            "RAISE EXCEPTION '交付状态不能回退'; END IF; "
            "IF (to_jsonb(NEW)-ARRAY['status','result_state','received_at','received_by',"
            "'decision_ref','evidence_refs','reason','result_ref','error','version']) "
            "IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','result_state','received_at',"
            "'received_by','decision_ref','evidence_refs','reason','result_ref','error','version']) "
            "THEN RAISE EXCEPTION '交付依据不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER delivery_guard BEFORE UPDATE OR DELETE ON assets.delivery "
            "FOR EACH ROW EXECUTE FUNCTION assets.protect_delivery()"
        )
    )
    op.execute(sa.text("ALTER TABLE assets.delivery ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE assets.delivery FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            "CREATE POLICY scoped_access ON assets.delivery USING "
            "(environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
            "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
            "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
            "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
        )
    )


def downgrade() -> None:
    raise RuntimeError("交付记录不允许自动降级")
