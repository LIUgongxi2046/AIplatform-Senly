from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016_assets_versions"
down_revision = "0015_identity_management"
branch_labels = None
depends_on = None

TABLES = ("content", "revision", "validation", "decision", "command")


def scope_columns() -> list[sa.Column[UUID]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("assets"))
    op.create_table(
        "content",
        *scope_columns(),
        sa.Column("content_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("schema_ref", sa.String(256), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "content_id"),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="content_checksum"),
        sa.CheckConstraint("jsonb_typeof(content)='object'", name="content_object"),
        schema="assets",
    )
    op.create_table(
        "revision",
        *scope_columns(),
        sa.Column("asset_revision_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("project_id", sa.Uuid()),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("content_ref", sa.Uuid(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("review_ref", sa.Uuid()),
        sa.Column("evaluation_ref", sa.Uuid()),
        sa.Column("manifest_ref", sa.Uuid()),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "asset_revision_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "asset_id", "revision"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "content_ref"],
            [
                "assets.content.environment_id",
                "assets.content.organization_id",
                "assets.content.content_id",
            ],
        ),
        sa.CheckConstraint("revision>0 AND version>0", name="revision_positive_versions"),
        sa.CheckConstraint("updated_at>=created_at", name="revision_times"),
        sa.CheckConstraint(
            "status IN ('Draft','Validating','ReviewPending','Published','Disabled')",
            name="revision_status",
        ),
        sa.CheckConstraint(
            "review_state IN ('Draft','PendingReview','Approved','Rejected')",
            name="revision_review_state",
        ),
        sa.CheckConstraint(
            "status <> 'Published' OR (review_state='Approved' AND review_ref IS NOT NULL "
            "AND evaluation_ref IS NOT NULL AND manifest_ref IS NOT NULL)",
            name="revision_published_evidence",
        ),
        schema="assets",
    )
    op.create_table(
        "validation",
        *scope_columns(),
        sa.Column("validation_id", sa.Uuid(), nullable=False),
        sa.Column("asset_revision_id", sa.Uuid(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("checks", JSONB(), nullable=False),
        sa.Column("dependency_versions", JSONB(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "validation_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "validation_id",
            "asset_revision_id",
            "checksum",
            name="validation_revision_content",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "asset_revision_id"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
        ),
        sa.CheckConstraint(
            "jsonb_typeof(checks)='array' AND jsonb_array_length(checks)>0 AND "
            "jsonb_typeof(dependency_versions)='array'",
            name="validation_checks",
        ),
        schema="assets",
    )
    op.create_table(
        "decision",
        *scope_columns(),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("asset_revision_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("expected_version", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("evaluation_ref", sa.Uuid()),
        sa.Column("dependency_versions", JSONB(), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "decision_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "decision_id",
            "asset_revision_id",
            name="decision_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "asset_revision_id"],
            [
                "assets.revision.environment_id",
                "assets.revision.organization_id",
                "assets.revision.asset_revision_id",
            ],
        ),
        sa.CheckConstraint(
            "operation IN ('asset_revision.submit','asset_revision.review',"
            "'asset_revision.publish','asset_revision.disable') AND expected_version>0",
            name="decision_operation",
        ),
        schema="assets",
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(128), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation", "idempotency_key"
        ),
        sa.CheckConstraint("request_digest ~ '^[a-f0-9]{64}$'", name="command_digest"),
        schema="assets",
    )
    op.create_foreign_key(
        "revision_evaluation_content",
        "revision",
        "validation",
        ["environment_id", "organization_id", "evaluation_ref", "asset_revision_id", "checksum"],
        ["environment_id", "organization_id", "validation_id", "asset_revision_id", "checksum"],
        source_schema="assets",
        referent_schema="assets",
    )
    for field in ("review_ref", "manifest_ref"):
        op.create_foreign_key(
            "revision_" + field,
            "revision",
            "decision",
            ["environment_id", "organization_id", field, "asset_revision_id"],
            ["environment_id", "organization_id", "decision_id", "asset_revision_id"],
            source_schema="assets",
            referent_schema="assets",
        )
    for table in TABLES:
        op.execute(sa.text(f"ALTER TABLE assets.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE assets.{table} FORCE ROW LEVEL SECURITY"))
        predicate = (
            "environment_id=nullif(current_setting('senly.environment_id',true),'')::uuid AND "
            "organization_id=nullif(current_setting('senly.organization_id',true),'')::uuid"
        )
        op.execute(
            sa.text(
                f"CREATE POLICY scope_policy ON assets.{table} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
    op.create_index(
        "content_directory",
        "content",
        ["environment_id", "organization_id", "kind", "created_at", "content_id"],
        schema="assets",
    )
    op.create_index(
        "revision_directory",
        "revision",
        ["environment_id", "organization_id", "kind", "status", "created_at", "asset_revision_id"],
        schema="assets",
    )
    op.execute(
        sa.text("""
        CREATE FUNCTION assets.reject_immutable_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '不可变资产记录不能修改或删除';
        END $$;
    """)
    )
    for table in ("content", "validation", "decision", "command"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON assets.{table} "
                "FOR EACH ROW EXECUTE FUNCTION assets.reject_immutable_change()"
            )
        )
    op.execute(
        sa.text("""
        CREATE FUNCTION assets.guard_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE source assets.content%ROWTYPE;
        BEGIN
            IF TG_OP='DELETE' THEN
                RAISE EXCEPTION '资产历史版本不能删除';
            END IF;
            SELECT * INTO STRICT source FROM assets.content
            WHERE environment_id=NEW.environment_id AND organization_id=NEW.organization_id
              AND content_id=NEW.content_ref;
            IF (NEW.kind,NEW.schema_version,NEW.checksum) IS DISTINCT FROM
               (source.kind,source.schema_version,source.checksum) THEN
                RAISE EXCEPTION '资产版本与正文类别及摘要不一致';
            END IF;
            IF TG_OP='INSERT' THEN
                IF NEW.version<>1 OR NEW.status<>'Draft' OR NEW.review_state<>'Draft'
                   OR NEW.review_ref IS NOT NULL OR NEW.evaluation_ref IS NOT NULL
                   OR NEW.manifest_ref IS NOT NULL THEN
                    RAISE EXCEPTION '新资产版本需要使用草稿状态';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.environment_id,NEW.organization_id,NEW.asset_revision_id,NEW.asset_id,
                NEW.revision,NEW.project_id,NEW.kind,NEW.schema_version,NEW.content_ref,
                NEW.checksum,NEW.created_at,NEW.created_by) IS DISTINCT FROM
               (OLD.environment_id,OLD.organization_id,OLD.asset_revision_id,OLD.asset_id,
                OLD.revision,OLD.project_id,OLD.kind,OLD.schema_version,OLD.content_ref,
                OLD.checksum,OLD.created_at,OLD.created_by) THEN
                RAISE EXCEPTION '资产版本正文及来源不能修改';
            END IF;
            IF NEW.version<>OLD.version+1 OR OLD.status='Disabled' THEN
                RAISE EXCEPTION '资产当前版本或状态不允许更新';
            END IF;
            IF NOT ((OLD.status='Draft' AND NEW.status IN ('Draft','ReviewPending')) OR
                    (OLD.status='ReviewPending' AND
                     NEW.status IN ('Draft','ReviewPending','Published')) OR
                    (OLD.status='Published' AND NEW.status='Disabled')) THEN
                RAISE EXCEPTION '资产状态转换无效';
            END IF;
            IF NEW.status='Published' AND NOT EXISTS (
                SELECT 1 FROM assets.decision d JOIN assets.validation v
                ON v.environment_id=d.environment_id AND v.organization_id=d.organization_id
                   AND v.validation_id=d.evaluation_ref
                WHERE d.environment_id=NEW.environment_id AND d.organization_id=NEW.organization_id
                   AND d.decision_id=NEW.review_ref AND d.asset_revision_id=NEW.asset_revision_id
                   AND d.operation='asset_revision.review' AND d.details->>'decision'='APPROVE'
                   AND d.evaluation_ref=NEW.evaluation_ref AND v.passed
                   AND v.asset_revision_id=NEW.asset_revision_id AND v.checksum=NEW.checksum
            ) THEN
                RAISE EXCEPTION '资产发布缺少当前版本的审核及校验';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER revision_guard BEFORE INSERT OR UPDATE OR DELETE ON assets.revision
        FOR EACH ROW EXECUTE FUNCTION assets.guard_revision();
    """)
    )


def downgrade() -> None:
    raise RuntimeError("资产历史需要保留，数据库迁移不提供自动逆向操作")
