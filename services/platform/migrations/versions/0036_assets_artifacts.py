from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0036_assets_artifacts"
down_revision = "0035_runtime_step_output"
branch_labels = None
depends_on = None


def scope_columns() -> list[sa.Column[UUID]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "artifact_version",
        *scope_columns(),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_version", sa.BigInteger(), nullable=False),
        sa.Column("asset_revision_id", sa.Uuid(), nullable=False),
        sa.Column("object_ref", sa.Uuid(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("source_run_id", sa.Uuid(), nullable=False),
        sa.Column("template_ref", sa.Uuid()),
        sa.Column("source_refs", JSONB(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("license_ref", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "artifact_id", "artifact_version"
        ),
        sa.UniqueConstraint("environment_id", "organization_id", "asset_revision_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "artifact_id", "artifact_version", "checksum"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "asset_revision_id"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "object_ref", "checksum"],
            [
                "content.object_content.environment_id",
                "content.object_content.organization_id",
                "content.object_content.object_id",
                "content.object_content.checksum",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "source_run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("artifact_version>0", name="artifact_version_positive"),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="artifact_checksum"),
        sa.CheckConstraint("length(purpose)>0 AND length(media_type)>0", name="artifact_metadata"),
        sa.CheckConstraint("jsonb_typeof(source_refs)='array'", name="artifact_sources"),
        schema="assets",
    )
    op.create_table(
        "artifact_read",
        *scope_columns(),
        sa.Column("read_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_version", sa.BigInteger(), nullable=False),
        sa.Column("reader_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("authorization_ref", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "read_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "artifact_id", "artifact_version", "checksum"],
            [
                "assets.artifact_version.environment_id",
                "assets.artifact_version.organization_id",
                "assets.artifact_version.artifact_id",
                "assets.artifact_version.artifact_version",
                "assets.artifact_version.checksum",
            ],
        ),
        sa.CheckConstraint(
            "policy_version>0 AND artifact_version>0", name="artifact_read_versions"
        ),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="artifact_read_checksum"),
        sa.CheckConstraint("length(purpose)>0", name="artifact_read_purpose"),
        schema="assets",
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION assets.verify_artifact_version() RETURNS trigger "
            "LANGUAGE plpgsql SET search_path=pg_catalog,assets,content AS $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM assets.revision r "
            "JOIN assets.content c ON c.environment_id=r.environment_id "
            "AND c.organization_id=r.organization_id AND c.content_id=r.content_ref "
            "JOIN content.object_content o ON o.environment_id=r.environment_id "
            "AND o.organization_id=r.organization_id AND o.object_id=NEW.object_ref "
            "WHERE r.environment_id=NEW.environment_id "
            "AND r.organization_id=NEW.organization_id "
            "AND r.asset_revision_id=NEW.asset_revision_id AND r.kind='ARTIFACT' "
            "AND r.asset_id=NEW.artifact_id AND r.revision=NEW.artifact_version "
            "AND c.kind='ARTIFACT' AND c.schema_version='1.0.0' "
            "AND c.schema_ref='urn:senly:lld:assets:1.0.0#/$defs/ArtifactDefinition' "
            "AND c.content->>'artifact_id'=NEW.artifact_id::text "
            "AND c.content->>'artifact_version'=NEW.artifact_version::text "
            "AND c.content->>'object_ref'=NEW.object_ref::text "
            "AND c.content->>'source_run_id'=NEW.source_run_id::text "
            "AND c.content->>'template_ref' IS NOT DISTINCT FROM NEW.template_ref::text "
            "AND c.content->'source_refs'=NEW.source_refs "
            "AND c.content->>'purpose'=NEW.purpose "
            "AND c.content->>'license_ref'=NEW.license_ref::text "
            "AND c.content->>'retention_policy_id'=NEW.retention_policy_id::text "
            "AND c.content->>'media_type'=NEW.media_type AND o.media_type=NEW.media_type "
            "AND c.content->>'checksum'=NEW.checksum AND o.checksum=NEW.checksum) THEN "
            "RAISE EXCEPTION '成果文件必须关联同一范围及固定版本的ARTIFACT内容'; "
            "END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        "CREATE TRIGGER artifact_version_binding BEFORE INSERT ON assets.artifact_version "
        "FOR EACH ROW EXECUTE FUNCTION assets.verify_artifact_version()"
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION assets.protect_artifact_evidence() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "RAISE EXCEPTION '成果版本及读取证据不可修改'; END $$"
        )
    )
    for table in ("artifact_version", "artifact_read"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON assets.{table} "
                "FOR EACH ROW EXECUTE FUNCTION assets.protect_artifact_evidence()"
            )
        )
        op.execute(sa.text(f"ALTER TABLE assets.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE assets.{table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON assets.{table} USING "
                "(environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
                "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
                "WITH CHECK "
                "(environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
                "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
            )
        )


def downgrade() -> None:
    raise RuntimeError("成果版本及读取证据不允许自动降级")
