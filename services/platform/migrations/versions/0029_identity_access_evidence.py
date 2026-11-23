import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0029_identity_access_evidence"
down_revision = "0028_directory_commit"
branch_labels = None
depends_on = None

TABLES = ("separation_check", "consumer_snapshot", "effect_receipt")
HASH = "char_length({0})=64 AND {0} ~ '^[a-f0-9]{{64}}$'"


def upgrade() -> None:
    op.create_table(
        "separation_check",
        sa.Column("check_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("rule_policy_version", sa.BigInteger(), nullable=False),
        sa.Column("rule_ref", sa.String(256), nullable=False),
        sa.Column("rule_digest", sa.CHAR(64), nullable=False),
        sa.Column("applicant_id", sa.Uuid(), nullable=False),
        sa.Column("decider_id", sa.Uuid(), nullable=False),
        sa.Column("actions", ARRAY(sa.Text()), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("requested_scope_ref", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence_ref", sa.String(256), nullable=False),
        sa.PrimaryKeyConstraint("check_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id"],
            [
                "identity.managed_resource.environment_id",
                "identity.managed_resource.organization_id",
                "identity.managed_resource.resource_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "applicant_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "decider_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("rule_policy_version>0", name="separation_check_rule_version"),
        sa.CheckConstraint(HASH.format("rule_digest"), name="separation_check_rule_digest"),
        sa.CheckConstraint("cardinality(actions)>0", name="separation_check_actions"),
        sa.CheckConstraint("length(purpose)>0", name="separation_check_purpose"),
        sa.CheckConstraint(
            "outcome IN ('Compatible','Incompatible')", name="separation_check_outcome"
        ),
        sa.CheckConstraint("length(evidence_ref)>0", name="separation_check_evidence"),
        sa.CheckConstraint(
            "decider_id<>applicant_id OR outcome='Incompatible'",
            name="separation_check_distinct",
        ),
        schema="identity",
    )
    op.create_table(
        "consumer_snapshot",
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("digest", sa.CHAR(64), nullable=False),
        sa.Column("consumers", JSONB(), nullable=False),
        sa.Column("consumer_count", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("snapshot_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id"],
            [
                "identity.managed_resource.environment_id",
                "identity.managed_resource.organization_id",
                "identity.managed_resource.resource_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "created_by"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("policy_version>0", name="consumer_snapshot_policy_version"),
        sa.CheckConstraint(HASH.format("digest"), name="consumer_snapshot_digest"),
        sa.CheckConstraint(
            "jsonb_typeof(consumers)='array' AND consumer_count=jsonb_array_length(consumers) "
            "AND consumer_count>=0",
            name="consumer_snapshot_count",
        ),
        schema="identity",
    )
    op.create_table(
        "effect_receipt",
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_ref", sa.String(256), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("enforced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verification_ref", sa.Uuid(), nullable=True),
        sa.Column("audit_event_id", sa.Uuid(), nullable=False),
        sa.Column("error", JSONB(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("receipt_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "grant_id"],
            [
                "identity.managed_resource.environment_id",
                "identity.managed_resource.organization_id",
                "identity.managed_resource.resource_id",
            ],
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "grant_id",
            "consumer_ref",
            "policy_version",
            name="effect_receipt_consumer",
        ),
        sa.CheckConstraint("policy_version>0", name="effect_receipt_policy_version"),
        sa.CheckConstraint("length(consumer_ref)>0", name="effect_receipt_consumer_ref"),
        sa.CheckConstraint(
            "state IN ('Applied','Failed','Unknown')", name="effect_receipt_state"
        ),
        schema="identity",
    )
    for name in TABLES:
        op.execute(
            sa.text(
                f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON identity.{name} "
                "FOR EACH ROW EXECUTE FUNCTION identity.reject_management_mutation()"
            )
        )
        scope = "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid"
        op.execute(sa.text(f"ALTER TABLE identity.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE identity.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY identity_scope ON identity.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="identity")
