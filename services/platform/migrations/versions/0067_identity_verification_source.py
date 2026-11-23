import sqlalchemy as sa
from alembic import op

revision = "0067_identity_verify_source"
down_revision = "0066_personal_notification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_source_revision",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "resource_id", "verification_profile_ref",
            "verification_ref",
        )),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source_record_ref", sa.Text(), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("expected_version", sa.BigInteger(), nullable=False),
        sa.Column("definition_digest", sa.CHAR(64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "kind", "resource_id", "source_record_ref",
            "source_version",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "resource_id"],
            ["identity.managed_resource.environment_id",
             "identity.managed_resource.organization_id",
             "identity.managed_resource.resource_id"], name="verification_source_resource_fk",
        ),
        sa.CheckConstraint(
            "kind IN ('organizations','identity-mappings','service-identities','workspaces')",
            name="verification_source_kind",
        ),
        sa.CheckConstraint(
            "source_version > 0 AND expected_version > 0 AND length(btrim(source_record_ref)) > 0 "
            "AND definition_digest ~ '^[a-f0-9]{64}$' AND expires_at > verified_at "
            "AND (revoked_at IS NULL OR revoked_at >= verified_at)",
            name="verification_source_valid",
        ),
        schema="identity",
    )
    op.execute("ALTER TABLE identity.verification_source_revision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity.verification_source_revision FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY verification_source_scope ON identity.verification_source_revision USING ("
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
        "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
    )
    op.execute(
        "CREATE TRIGGER verification_source_immutable BEFORE UPDATE OR DELETE "
        "ON identity.verification_source_revision FOR EACH ROW "
        "EXECUTE FUNCTION metering.reject_mutation()"
    )


def downgrade() -> None:
    raise RuntimeError("身份核查来源记录不允许自动降级")
