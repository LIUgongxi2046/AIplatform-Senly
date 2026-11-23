import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0021_metering_approval"
down_revision = "0020_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.lock_principal(p_environment uuid, p_principal uuid) "
            "RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ "
            "BEGIN IF p_environment IS NULL OR p_principal IS NULL OR "
            "p_environment IS DISTINCT FROM "
            "NULLIF(current_setting('senly.environment_id',true),'')::uuid THEN "
            "RAISE EXCEPTION 'Identity lock scope denied'; END IF; "
            "PERFORM 1 FROM identity.principal WHERE environment_id=p_environment "
            "AND principal_id=p_principal FOR SHARE; RETURN FOUND; END $$"
        )
    )
    op.execute(sa.text("REVOKE ALL ON FUNCTION identity.lock_principal(uuid,uuid) FROM PUBLIC"))
    op.add_column("budget_scope", sa.Column("scope_kind", sa.String(32)), schema="metering")
    op.add_column("budget_scope", sa.Column("subject_ref", sa.Uuid()), schema="metering")
    op.add_column(
        "budget_scope",
        sa.Column("state", sa.String(16), nullable=False, server_default="Active"),
        schema="metering",
    )
    op.add_column("budget_scope", sa.Column("created_by", sa.Uuid()), schema="metering")
    op.add_column(
        "budget_scope",
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        schema="metering",
    )
    op.add_column(
        "budget_scope",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        schema="metering",
    )
    op.add_column("budget_scope", sa.Column("approved_by", sa.Uuid()), schema="metering")
    op.add_column(
        "budget_scope", sa.Column("approved_at", sa.DateTime(timezone=True)), schema="metering"
    )
    op.add_column("budget_scope", sa.Column("latest_adjustment_ref", sa.Uuid()), schema="metering")
    op.alter_column("budget_scope", "approval_ref", nullable=True, schema="metering")
    op.create_check_constraint(
        "budget_scope_state",
        "budget_scope",
        "state IN ('Draft','Active','Disabled','Expired')",
        schema="metering",
    )
    op.create_check_constraint(
        "budget_scope_kind",
        "budget_scope",
        "scope_kind IS NULL OR scope_kind IN ('ENVIRONMENT','ORGANIZATION','DEPARTMENT',"
        "'COST_CENTER','EMPLOYEE','SERVICE','APPLICATION','RUN','CALL_CLASS')",
        schema="metering",
    )
    op.create_table(
        "budget_adjustment",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("adjustment_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("expected_scope_version", sa.BigInteger(), nullable=False),
        sa.Column("requested_limit_amount", sa.Numeric(24, 8), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("reviewed_by", sa.Uuid()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("approval_ref", sa.Uuid()),
        sa.Column("review_reason", sa.Text()),
        sa.Column("review_evidence_refs", JSONB()),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "adjustment_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
        ),
        sa.CheckConstraint("expected_scope_version>0 AND version>0 AND requested_limit_amount>=0"),
        sa.CheckConstraint("valid_until>valid_from AND currency ~ '^[A-Z]{3}$'"),
        sa.CheckConstraint(
            "length(trim(reason))>0 AND jsonb_typeof(evidence_refs)='array' "
            "AND jsonb_array_length(evidence_refs)>0"
        ),
        sa.CheckConstraint("state IN ('Pending','Approved','Rejected','Superseded')"),
        sa.CheckConstraint(
            "(state='Pending' AND reviewed_by IS NULL AND reviewed_at IS NULL "
            "AND approval_ref IS NULL "
            "AND review_reason IS NULL AND review_evidence_refs IS NULL) OR "
            "(state IN ('Approved','Rejected') AND reviewed_by IS NOT NULL "
            "AND reviewed_by<>created_by AND reviewed_at IS NOT NULL AND approval_ref IS NOT NULL "
            "AND length(trim(review_reason))>0 AND jsonb_typeof(review_evidence_refs)='array' "
            "AND jsonb_array_length(review_evidence_refs)>0) "
            "OR state='Superseded'"
        ),
        schema="metering",
    )
    op.create_index(
        "budget_adjustment_scope",
        "budget_adjustment",
        ["environment_id", "organization_id", "scope_id", "created_at"],
        schema="metering",
    )
    op.execute(sa.text("ALTER TABLE metering.budget_adjustment ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE metering.budget_adjustment FORCE ROW LEVEL SECURITY"))
    op.execute(
        sa.text(
            "CREATE POLICY metering_scope ON metering.budget_adjustment USING ("
            "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
            "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
            "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')"
            "::uuid "
            "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION metering.protect_adjustment() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' OR OLD.state<>'Pending' OR NEW.state NOT IN "
            "('Approved','Rejected','Superseded') OR NEW.version<>OLD.version+1 OR "
            "(to_jsonb(NEW)-'state'-'reviewed_by'-'reviewed_at'-'approval_ref'-'review_reason'-"
            "'review_evidence_refs'-'version'-'updated_at') IS DISTINCT FROM "
            "(to_jsonb(OLD)-'state'-'reviewed_by'-'reviewed_at'-'approval_ref'-'review_reason'-"
            "'review_evidence_refs'-'version'-'updated_at') THEN "
            "RAISE EXCEPTION 'Invalid budget adjustment transition'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER budget_adjustment_guard BEFORE UPDATE OR DELETE "
            "ON metering.budget_adjustment FOR EACH ROW EXECUTE FUNCTION "
            "metering.protect_adjustment()"
        )
    )
    op.execute(
        sa.text(
            "CREATE OR REPLACE FUNCTION metering.protect_budget_identity() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN IF (NEW.environment_id,NEW.organization_id,NEW.scope_id,"
            "NEW.parent_scope_id,NEW.currency,NEW.scope_kind,NEW.subject_ref,NEW.created_by) "
            "IS DISTINCT FROM (OLD.environment_id,OLD.organization_id,OLD.scope_id,"
            "OLD.parent_scope_id,OLD.currency,OLD.scope_kind,OLD.subject_ref,OLD.created_by) THEN "
            "RAISE EXCEPTION 'Immutable budget identity'; END IF; "
            "IF (NEW.valid_from,NEW.valid_until) IS DISTINCT FROM (OLD.valid_from,OLD.valid_until) "
            "AND NOT EXISTS (SELECT 1 FROM metering.budget_adjustment a WHERE "
            "a.environment_id=OLD.environment_id AND a.organization_id=OLD.organization_id "
            "AND a.scope_id=OLD.scope_id AND a.adjustment_id=NEW.latest_adjustment_ref "
            "AND a.state='Approved' AND a.expected_scope_version=OLD.version "
            "AND a.valid_from=NEW.valid_from AND a.valid_until=NEW.valid_until "
            "AND a.requested_limit_amount=NEW.limit_amount AND a.approval_ref=NEW.approval_ref "
            "AND NEW.version=OLD.version+1) THEN "
            "RAISE EXCEPTION 'Budget period requires approved adjustment'; END IF; "
            "RETURN NEW; END $$"
        )
    )


def downgrade() -> None:
    raise RuntimeError("预算申请及审批记录不允许自动降级")
