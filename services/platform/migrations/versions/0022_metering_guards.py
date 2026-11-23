import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022_metering_guards"
down_revision = "0021_metering_approval"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "budget_review_required_fields",
        "budget_adjustment",
        "state NOT IN ('Approved','Rejected') OR (reviewed_by IS NOT NULL "
        "AND reviewed_at IS NOT NULL AND approval_ref IS NOT NULL AND review_reason IS NOT NULL "
        "AND review_evidence_refs IS NOT NULL)",
        schema="metering",
    )
    op.create_table(
        "budget_command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("request_document", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation", "client_key"
        ),
        sa.CheckConstraint("length(client_key)>0 AND request_hash ~ '^[a-f0-9]{64}$'"),
        sa.CheckConstraint("jsonb_typeof(request_document)='object'"),
        schema="metering",
    )
    op.execute(sa.text("ALTER TABLE metering.budget_command ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE metering.budget_command FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            "CREATE POLICY metering_scope ON metering.budget_command USING ("
            "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
            "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
            "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')"
            "::uuid AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
            "::uuid)"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER budget_command_immutable BEFORE UPDATE OR DELETE ON "
            "metering.budget_command FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION metering.protect_approved_budget() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF OLD.created_by IS NOT NULL AND "
            "((NEW.limit_amount,NEW.valid_from,NEW.valid_until,NEW.approval_ref,NEW.approved_by,"
            "NEW.approved_at) IS DISTINCT FROM (OLD.limit_amount,OLD.valid_from,OLD.valid_until,"
            "OLD.approval_ref,OLD.approved_by,OLD.approved_at) OR "
            "(OLD.state<>'Active' AND NEW.state='Active')) AND NOT EXISTS ("
            "SELECT 1 FROM metering.budget_adjustment a WHERE "
            "a.environment_id=OLD.environment_id AND a.organization_id=OLD.organization_id "
            "AND a.scope_id=OLD.scope_id AND a.adjustment_id=NEW.latest_adjustment_ref "
            "AND a.state='Approved' AND a.expected_scope_version=OLD.version "
            "AND a.valid_from=NEW.valid_from AND a.valid_until=NEW.valid_until "
            "AND a.requested_limit_amount=NEW.limit_amount AND a.approval_ref=NEW.approval_ref "
            "AND a.reviewed_by=NEW.approved_by AND a.reviewed_at=NEW.approved_at "
            "AND NEW.version=OLD.version+1) THEN "
            "RAISE EXCEPTION 'Budget change requires approved adjustment'; END IF; "
            "RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER approved_budget_guard BEFORE UPDATE ON metering.budget_scope "
            "FOR EACH ROW EXECUTE FUNCTION metering.protect_approved_budget()"
        )
    )


def downgrade() -> None:
    raise RuntimeError("预算审批记录不允许自动降级")
