import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0090_access_grant_decision"
down_revision = "0089_model_cancel_reconcile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "access_grant_decision",
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("decision_ref", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("applicant_id", sa.Uuid(), nullable=False),
        sa.Column("decider_id", sa.Uuid(), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("approved_expires_at", sa.DateTime(timezone=True)),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("role_policy_version", sa.BigInteger(), nullable=False),
        sa.Column("permission_ref", sa.Uuid(), nullable=False),
        sa.Column("permission_revision", sa.BigInteger(), nullable=False),
        sa.Column("permission_digest", sa.CHAR(64), nullable=False),
        sa.Column("separation_ref", sa.Uuid(), nullable=False),
        sa.Column("separation_version", sa.BigInteger(), nullable=False),
        sa.Column("separation_digest", sa.CHAR(64), nullable=False),
        sa.Column("separation_rule_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "decision_ref"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "result_version",
            name="access_decision_revision_unique",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id", "result_version"],
            [
                "tooling.access_grant_revision.environment_id",
                "tooling.access_grant_revision.organization_id",
                "tooling.access_grant_revision.grant_id",
                "tooling.access_grant_revision.version",
            ],
            name="access_decision_revision_fk",
        ),
        sa.CheckConstraint(
            "environment_id=environment_id::uuid::text "
            "AND organization_id=organization_id::uuid::text "
            "AND result_version>0 AND role_policy_version>0 AND permission_revision>0 "
            "AND separation_version>0 AND permission_digest ~ '^[a-f0-9]{64}$' "
            "AND separation_digest ~ '^[a-f0-9]{64}$' AND length(btrim(reason))>0 "
            "AND jsonb_typeof(evidence_refs)='array' AND jsonb_array_length(evidence_refs)>0 "
            "AND decision IN ('APPROVE','REJECT') "
            "AND ((decision='APPROVE' AND approved_expires_at IS NOT NULL) "
            "OR (decision='REJECT' AND approved_expires_at IS NULL))",
            name="access_decision_valid",
        ),
        schema="tooling",
    )
    op.execute("ALTER TABLE tooling.access_grant_decision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tooling.access_grant_decision FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY access_grant_decision_scope ON tooling.access_grant_decision
        USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),''))
        WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')
          AND organization_id=NULLIF(current_setting('senly.organization_id',true),''))
    """)
    op.execute("""
        CREATE FUNCTION tooling.guard_access_grant_decision() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        DECLARE original jsonb;
        BEGIN
          SELECT r.payload INTO STRICT original FROM tooling.access_grant_revision r
            WHERE r.environment_id=NEW.environment_id AND r.organization_id=NEW.organization_id
              AND r.grant_id=NEW.grant_id AND r.version=NEW.result_version;
          IF original->>'decision_ref' IS DISTINCT FROM NEW.decision_ref::text
             OR original->>'requested_by' IS DISTINCT FROM NEW.applicant_id::text
             OR original->>'decided_by' IS DISTINCT FROM NEW.decider_id::text
             OR (original->>'decided_at')::timestamptz IS DISTINCT FROM NEW.decided_at
             OR original#>>'{definition,policy_ref}' IS DISTINCT FROM NEW.role_id::text
             OR original#>>'{definition,scope_ref}' IS DISTINCT FROM NEW.scope_ref::text
             OR (NEW.decision='APPROVE' AND (
               original->>'status'<>'Approved' OR
               original->>'policy_version' IS DISTINCT FROM NEW.role_policy_version::text OR
               original->>'approved_scope_ref' IS DISTINCT FROM NEW.scope_ref::text OR
               (original->>'approved_expires_at')::timestamptz
                 IS DISTINCT FROM NEW.approved_expires_at
             )) OR (NEW.decision='REJECT' AND original->>'status'<>'Rejected') THEN
            RAISE EXCEPTION '访问授权决定与原版本不一致' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER access_grant_decision_binding BEFORE INSERT ON tooling.access_grant_decision
        FOR EACH ROW EXECUTE FUNCTION tooling.guard_access_grant_decision()
    """)
    op.execute("""
        CREATE TRIGGER access_grant_decision_immutable BEFORE UPDATE OR DELETE
        ON tooling.access_grant_decision FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()
    """)
    op.execute("""
        CREATE FUNCTION tooling.require_access_grant_decision() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NEW.payload->>'status' IN ('Approved','Rejected') AND NOT EXISTS (
            SELECT 1 FROM tooling.access_grant_decision d
              WHERE d.environment_id=NEW.environment_id AND d.organization_id=NEW.organization_id
                AND d.grant_id=NEW.grant_id AND d.result_version<=NEW.version
                AND d.decision_ref::text=NEW.payload->>'decision_ref'
          ) THEN
            RAISE EXCEPTION '访问授权缺少原审批依据' USING ERRCODE='23514';
          END IF;
          RETURN NULL;
        END;
        $$
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER access_grant_decision_required AFTER INSERT
        ON tooling.access_grant_revision DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION tooling.require_access_grant_decision()
    """)


def downgrade() -> None:
    raise RuntimeError("访问授权原审批依据不能自动降级")
