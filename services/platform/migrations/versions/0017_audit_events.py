import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017_audit_events"
down_revision = "0016_assets_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("governance"))
    op.create_table(
        "audit_sequence",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("object_hash", sa.LargeBinary(), nullable=False),
        sa.Column("object_ref", sa.String(4000), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "object_hash"),
        sa.CheckConstraint("sequence>=0", name="audit_sequence_positive"),
        sa.CheckConstraint(
            "length(object_ref)>0 AND octet_length(object_hash)=32 AND "
            "object_hash=sha256(convert_to(object_ref,'UTF8'))",
            name="audit_sequence_object",
        ),
        schema="governance",
    )
    op.execute(
        sa.text(
            """
            CREATE FUNCTION governance.valid_audit_evidence(document jsonb)
            RETURNS boolean LANGUAGE sql IMMUTABLE STRICT AS $$
                SELECT jsonb_typeof(document)='array'
                  AND NOT jsonb_path_exists(document, '$[*] ? (@.type() != "string" || @ == "")')
                  AND jsonb_array_length(document)=(
                      SELECT count(DISTINCT item)
                      FROM jsonb_array_elements(document) AS evidence(item)
                  )
            $$
            """
        )
    )
    op.create_table(
        "audit_event",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(4000), nullable=False),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("step_id", sa.Uuid()),
        sa.Column("trace_id", sa.CHAR(32)),
        sa.Column("span_id", sa.CHAR(16)),
        sa.Column("parent_span_id", sa.CHAR(16)),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("object_ref", sa.String(4000), nullable=False),
        sa.Column("object_hash", sa.LargeBinary(), nullable=False),
        sa.Column("object_version", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("correction_of", sa.Uuid()),
        sa.Column("correction_reason", sa.Text()),
        sa.Column("integrity_state", sa.String(16), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "object_hash",
            "sequence",
            name="audit_event_object_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "object_hash"],
            [
                "governance.audit_sequence.environment_id",
                "governance.audit_sequence.organization_id",
                "governance.audit_sequence.object_hash",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "correction_of"],
            [
                "governance.audit_event.environment_id",
                "governance.audit_event.organization_id",
                "governance.audit_event.event_id",
            ],
        ),
        sa.CheckConstraint("version>0 AND sequence>0 AND object_version>0", name="audit_versions"),
        sa.CheckConstraint("length(event_type)>0", name="audit_event_type"),
        sa.CheckConstraint("step_id IS NULL OR run_id IS NOT NULL", name="audit_step_run"),
        sa.CheckConstraint(
            "(trace_id IS NULL OR trace_id ~ '^[a-f0-9]{32}$') AND "
            "(span_id IS NULL OR span_id ~ '^[a-f0-9]{16}$') AND "
            "(parent_span_id IS NULL OR parent_span_id ~ '^[a-f0-9]{16}$')",
            name="audit_trace",
        ),
        sa.CheckConstraint(
            "length(object_ref)>0 AND octet_length(object_hash)=32 AND "
            "object_hash=sha256(convert_to(object_ref,'UTF8'))",
            name="audit_object",
        ),
        sa.CheckConstraint(
            "outcome IN ('Accepted','Succeeded','Rejected','Failed','Unknown')",
            name="audit_outcome",
        ),
        sa.CheckConstraint(
            "integrity_state IN ('Pending','Complete','Gap')", name="audit_integrity"
        ),
        sa.CheckConstraint("governance.valid_audit_evidence(evidence_refs)", name="audit_evidence"),
        sa.CheckConstraint(
            "(correction_of IS NULL AND correction_reason IS NULL) OR "
            "(correction_of IS NOT NULL AND correction_of<>event_id AND "
            "correction_reason IS NOT NULL AND length(correction_reason)>0 "
            "AND jsonb_array_length(evidence_refs)>0)",
            name="audit_correction",
        ),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="audit_request_hash"),
        schema="governance",
    )
    op.create_index(
        "audit_event_directory",
        "audit_event",
        ["environment_id", "organization_id", "occurred_at", "event_id"],
        schema="governance",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in ("audit_sequence", "audit_event"):
        op.execute(sa.text(f"ALTER TABLE governance.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE governance.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY governance_scope ON governance.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION governance.protect_audit_sequence() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '审计序号记录不能删除'; END IF; "
            "IF (NEW.environment_id,NEW.organization_id,NEW.object_hash,NEW.object_ref) "
            "IS DISTINCT FROM (OLD.environment_id,OLD.organization_id,"
            "OLD.object_hash,OLD.object_ref) "
            "OR NEW.sequence<>OLD.sequence+1 THEN RAISE EXCEPTION '审计对象或序号无效'; "
            "END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER audit_sequence_identity BEFORE UPDATE OR DELETE "
            "ON governance.audit_sequence FOR EACH ROW "
            "EXECUTE FUNCTION governance.protect_audit_sequence()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION governance.verify_audit_sequence() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ DECLARE head governance.audit_sequence%ROWTYPE; BEGIN "
            "SELECT * INTO STRICT head FROM governance.audit_sequence "
            "WHERE environment_id=NEW.environment_id AND organization_id=NEW.organization_id "
            "AND object_hash=NEW.object_hash FOR SHARE; "
            "IF head.object_ref<>NEW.object_ref OR head.sequence<>NEW.sequence THEN "
            "RAISE EXCEPTION '审计事件与原对象序号不一致'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER audit_event_sequence BEFORE INSERT ON governance.audit_event "
            "FOR EACH ROW EXECUTE FUNCTION governance.verify_audit_sequence()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION governance.reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION '审计事件只允许追加'; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER audit_event_immutable BEFORE UPDATE OR DELETE "
            "ON governance.audit_event "
            "FOR EACH ROW EXECUTE FUNCTION governance.reject_audit_mutation()"
        )
    )


def downgrade() -> None:
    op.drop_table("audit_event", schema="governance")
    op.drop_table("audit_sequence", schema="governance")
    op.execute(sa.text("DROP FUNCTION governance.reject_audit_mutation()"))
    op.execute(sa.text("DROP FUNCTION governance.verify_audit_sequence()"))
    op.execute(sa.text("DROP FUNCTION governance.protect_audit_sequence()"))
    op.execute(sa.text("DROP FUNCTION governance.valid_audit_evidence(jsonb)"))
    op.execute(sa.schema.DropSchema("governance"))
