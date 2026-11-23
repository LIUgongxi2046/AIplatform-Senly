import sqlalchemy as sa
from alembic import op

revision = "0081_access_verify_source"
down_revision = "0080_notification_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "access_verification_source_revision",
        *(sa.Column(name, sa.Uuid(), nullable=False) for name in (
            "environment_id", "organization_id", "resource_id", "approved_scope_ref",
            "verification_ref", "source_check_ref",
        )),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source_record_ref", sa.Text(), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("resource_version", sa.BigInteger(), nullable=False),
        sa.Column("definition_digest", sa.CHAR(64), nullable=False),
        sa.Column("approved_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_version", sa.Text(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "resource_id", "source_record_ref",
            "source_version",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "resource_id", "kind"],
            ["identity.managed_resource.environment_id",
             "identity.managed_resource.organization_id",
             "identity.managed_resource.resource_id", "identity.managed_resource.resource_kind"],
            name="access_source_resource_kind_fk",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "resource_id", "resource_version"],
            ["identity.managed_revision.environment_id",
             "identity.managed_revision.organization_id",
             "identity.managed_revision.resource_id", "identity.managed_revision.version"],
            name="access_source_resource_revision_fk",
        ),
        sa.CheckConstraint(
            "kind='resource-authorizations' AND mode='SIMULATED'", name="access_source_kind"
        ),
        sa.CheckConstraint(
            "source_version > 0 AND resource_version > 0 AND length(btrim(source_record_ref)) > 0 "
            "AND length(btrim(policy_version)) > 0 AND definition_digest ~ '^[a-f0-9]{64}$' "
            "AND verified_at < expires_at AND expires_at <= approved_expires_at "
            "AND (revoked_at IS NULL OR revoked_at >= verified_at)", name="access_source_valid",
        ),
        schema="identity",
    )
    op.execute("ALTER TABLE identity.access_verification_source_revision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE identity.access_verification_source_revision FORCE ROW LEVEL SECURITY")
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    op.execute(
        "CREATE POLICY access_source_scope ON identity.access_verification_source_revision "
        f"USING ({predicate}) WITH CHECK ({predicate})"
    )
    op.execute(
        "CREATE TRIGGER access_source_immutable BEFORE UPDATE OR DELETE "
        "ON identity.access_verification_source_revision FOR EACH ROW "
        "EXECUTE FUNCTION metering.reject_mutation()"
    )


def downgrade() -> None:
    raise RuntimeError("访问核查来源记录不允许自动降级")
