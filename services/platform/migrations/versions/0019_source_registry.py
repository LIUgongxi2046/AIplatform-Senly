import sqlalchemy as sa
from alembic import op

revision = "0019_source_registry"
down_revision = "0018_content_uploads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_revision",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("source_ref", sa.String(1024), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "source_id", "source_version"),
        sa.CheckConstraint("length(source_version)>0 AND length(source_ref)>0"),
        schema="content",
    )
    op.create_table(
        "source_current",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("acl_version", sa.BigInteger(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "source_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "source_id", "source_version"],
            [
                "content.source_revision.environment_id",
                "content.source_revision.organization_id",
                "content.source_revision.source_id",
                "content.source_revision.source_version",
            ],
        ),
        sa.CheckConstraint("acl_version>0 AND revision>0"),
        schema="content",
    )
    op.create_table(
        "source_license",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("license_ref", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("evidence_ref", sa.String(1024), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "license_ref"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "source_id", "source_version"],
            [
                "content.source_revision.environment_id",
                "content.source_revision.organization_id",
                "content.source_revision.source_id",
                "content.source_revision.source_version",
            ],
        ),
        sa.CheckConstraint(
            "length(purpose)>0 AND length(evidence_ref)>0 AND valid_until>valid_from"
        ),
        schema="content",
    )
    op.create_table(
        "retention_rule",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("evidence_ref", sa.String(1024), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "retention_policy_id"),
        sa.CheckConstraint(
            "retention_days>0 AND length(purpose)>0 AND length(evidence_ref)>0 "
            "AND valid_until>valid_from"
        ),
        schema="content",
    )
    op.create_table(
        "source_acl",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("acl_version", sa.BigInteger(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint(
            "environment_id",
            "organization_id",
            "source_id",
            "source_version",
            "acl_version",
            "principal_id",
            "purpose",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "source_id", "source_version"],
            [
                "content.source_revision.environment_id",
                "content.source_revision.organization_id",
                "content.source_revision.source_id",
                "content.source_revision.source_version",
            ],
        ),
        sa.CheckConstraint("acl_version>0 AND length(purpose)>0 AND valid_until>valid_from"),
        schema="content",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in (
        "source_revision",
        "source_current",
        "source_license",
        "retention_rule",
        "source_acl",
    ):
        op.execute(sa.text(f"ALTER TABLE content.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE content.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON content.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
    op.execute(
        sa.text(
            "CREATE TRIGGER source_revision_immutable BEFORE UPDATE OR DELETE "
            "ON content.source_revision FOR EACH ROW EXECUTE FUNCTION content.reject_mutation()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_source_record() "
            "RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '来源依据不能删除'; END IF; "
            "IF OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL OR "
            "(to_jsonb(NEW)-'revoked_at') IS DISTINCT FROM (to_jsonb(OLD)-'revoked_at') "
            "THEN RAISE EXCEPTION '来源依据不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    for name in ("source_license", "retention_rule", "source_acl"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER source_record_guard BEFORE UPDATE OR DELETE ON content.{name} "
                "FOR EACH ROW EXECUTE FUNCTION content.protect_source_record()"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_source_current() "
            "RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '当前来源不能删除'; END IF; "
            "IF (NEW.environment_id,NEW.organization_id,NEW.source_id) IS DISTINCT FROM "
            "(OLD.environment_id,OLD.organization_id,OLD.source_id) OR "
            "NEW.revision<>OLD.revision+1 THEN RAISE EXCEPTION '当前来源版本无效'; END IF; "
            "RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER source_current_guard BEFORE UPDATE OR DELETE ON content.source_current "
            "FOR EACH ROW EXECUTE FUNCTION content.protect_source_current()"
        )
    )


def downgrade() -> None:
    raise RuntimeError("来源登记记录不允许自动降级")
