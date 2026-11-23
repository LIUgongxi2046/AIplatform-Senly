import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018_content_uploads"
down_revision = "0017_audit_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("content"))
    op.execute(sa.schema.CreateSchema("knowledge"))
    op.create_table(
        "source_policy",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("license_ref", sa.Uuid(), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("acl_version", sa.BigInteger(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("allowed_media_types", JSONB(), nullable=False),
        sa.Column("max_bytes", sa.BigInteger(), nullable=False),
        sa.Column("max_pages", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "policy_id", "version"),
        sa.CheckConstraint("version>0 AND acl_version>0 AND max_bytes>0 AND max_pages>0"),
        sa.CheckConstraint(
            "valid_until>valid_from AND length(source_version)>0 AND length(purpose)>0"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(allowed_media_types)='array' "
            "AND jsonb_array_length(allowed_media_types)>0"
        ),
        schema="content",
    )
    op.create_table(
        "upload_session",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("upload_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("object_key", sa.String(1024), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("document_id", sa.Uuid()),
        sa.Column("document_version", sa.BigInteger()),
        sa.Column("job_id", sa.Uuid()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "upload_id"),
        sa.UniqueConstraint("object_key"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "policy_id", "policy_version"],
            [
                "content.source_policy.environment_id",
                "content.source_policy.organization_id",
                "content.source_policy.policy_id",
                "content.source_policy.version",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "job_id"],
            ["runtime.job.environment_id", "runtime.job.organization_id", "runtime.job.job_id"],
        ),
        sa.CheckConstraint("size_bytes>0 AND policy_version>0 AND expires_at>created_at"),
        sa.CheckConstraint("checksum ~ '^[a-f0-9]{64}$'"),
        sa.CheckConstraint("length(name)>0 AND length(media_type)>0 AND length(purpose)>0"),
        sa.CheckConstraint(
            "(status='Open' AND document_id IS NULL AND document_version IS NULL "
            "AND job_id IS NULL) OR (status='Completed' AND document_id IS NOT NULL "
            "AND document_version IS NOT NULL AND document_version>0 AND job_id IS NOT NULL)"
        ),
        schema="content",
    )
    op.create_table(
        "upload_write",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("upload_id", sa.Uuid(), nullable=False),
        sa.Column("object_key", sa.String(1024), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stored_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "upload_id"),
        sa.UniqueConstraint("object_key"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "upload_id"],
            [
                "content.upload_session.environment_id",
                "content.upload_session.organization_id",
                "content.upload_session.upload_id",
            ],
        ),
        sa.CheckConstraint("size_bytes>0 AND checksum ~ '^[a-f0-9]{64}$'"),
        sa.CheckConstraint(
            "(status='Sending' AND stored_at IS NULL) OR "
            "(status='Stored' AND stored_at IS NOT NULL)"
        ),
        schema="content",
    )
    op.create_table(
        "promotion",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("upload_id", sa.Uuid(), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("object_key", sa.String(1024), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "upload_id"),
        sa.UniqueConstraint("object_key"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "upload_id"],
            [
                "content.upload_write.environment_id",
                "content.upload_write.organization_id",
                "content.upload_write.upload_id",
            ],
        ),
        sa.CheckConstraint(
            "(status='Sending' AND verified_at IS NULL) OR "
            "(status='Verified' AND verified_at IS NOT NULL)"
        ),
        schema="content",
    )
    op.create_table(
        "object_content",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("object_key", sa.String(1024), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "object_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "object_id", "checksum"),
        sa.UniqueConstraint("object_key"),
        sa.CheckConstraint("size_bytes>0 AND checksum ~ '^[a-f0-9]{64}$'"),
        schema="content",
    )
    op.create_table(
        "document_version",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_version", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("original_object_ref", sa.Uuid(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("license_ref", sa.Uuid(), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("acl_version", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "doc_id", "doc_version"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "source_id", "source_version", "checksum"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "original_object_ref", "checksum"],
            [
                "content.object_content.environment_id",
                "content.object_content.organization_id",
                "content.object_content.object_id",
                "content.object_content.checksum",
            ],
        ),
        sa.CheckConstraint("doc_version>0 AND acl_version>0 AND checksum ~ '^[a-f0-9]{64}$'"),
        sa.CheckConstraint(
            "status IN ('Draft','Submitted','Approved','Indexing','Published',"
            "'Rejected','Revoked','Deleted','Failed')"
        ),
        sa.CheckConstraint("valid_until IS NULL OR valid_from IS NULL OR valid_until>valid_from"),
        schema="knowledge",
    )
    op.create_foreign_key(
        "upload_document",
        "upload_session",
        "document_version",
        ["environment_id", "organization_id", "document_id", "document_version"],
        ["environment_id", "organization_id", "doc_id", "doc_version"],
        source_schema="content",
        referent_schema="knowledge",
    )
    op.create_table(
        "command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.CHAR(64), nullable=False),
        sa.Column("upload_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation", "idempotency_key"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "upload_id"],
            [
                "content.upload_session.environment_id",
                "content.upload_session.organization_id",
                "content.upload_session.upload_id",
            ],
        ),
        sa.CheckConstraint("request_digest ~ '^[a-f0-9]{64}$'"),
        schema="content",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for schema, name in (
        ("content", "source_policy"),
        ("content", "upload_session"),
        ("content", "upload_write"),
        ("content", "promotion"),
        ("content", "object_content"),
        ("content", "command"),
        ("knowledge", "document_version"),
    ):
        op.execute(sa.text(f"ALTER TABLE {schema}.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {schema}.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON {schema}.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.reject_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION '原件与命令记录不可修改'; END $$"
        )
    )
    for name in ("object_content", "command"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON content.{name} "
                "FOR EACH ROW EXECUTE FUNCTION content.reject_mutation()"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_upload_write() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '上传写入记录不能删除'; END IF; "
            "IF OLD.status<>'Sending' OR NEW.status<>'Stored' OR NEW.stored_at IS NULL OR "
            "(to_jsonb(NEW)-'status'-'stored_at') IS DISTINCT FROM "
            "(to_jsonb(OLD)-'status'-'stored_at') THEN "
            "RAISE EXCEPTION '上传写入记录不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER upload_write_transition BEFORE UPDATE OR DELETE "
            "ON content.upload_write FOR EACH ROW EXECUTE FUNCTION content.protect_upload_write()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_promotion() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '原件登记记录不能删除'; END IF; "
            "IF OLD.status<>'Sending' OR NEW.status<>'Verified' OR NEW.verified_at IS NULL OR "
            "(to_jsonb(NEW)-'status'-'verified_at') IS DISTINCT FROM "
            "(to_jsonb(OLD)-'status'-'verified_at') THEN "
            "RAISE EXCEPTION '原件登记记录不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER promotion_transition BEFORE UPDATE OR DELETE "
            "ON content.promotion FOR EACH ROW EXECUTE FUNCTION content.protect_promotion()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_policy() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN PERFORM pg_advisory_xact_lock(hashtextextended('content-policy:' || "
            "COALESCE(NEW.environment_id,OLD.environment_id)::text || ':' || "
            "COALESCE(NEW.organization_id,OLD.organization_id)::text || ':' || "
            "COALESCE(NEW.policy_id,OLD.policy_id)::text,0)); "
            "IF TG_OP='INSERT' THEN RETURN NEW; END IF; "
            "IF TG_OP='DELETE' THEN RAISE EXCEPTION '来源政策不能删除'; END IF; "
            "IF OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL OR "
            "(to_jsonb(NEW)-'revoked_at') IS DISTINCT FROM (to_jsonb(OLD)-'revoked_at') "
            "THEN RAISE EXCEPTION '来源政策版本不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER policy_immutable BEFORE INSERT OR UPDATE OR DELETE "
            "ON content.source_policy "
            "FOR EACH ROW EXECUTE FUNCTION content.protect_policy()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION knowledge.protect_document_origin() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '文档版本不能删除'; END IF; "
            "IF (to_jsonb(NEW)-'status'-'valid_from'-'valid_until') IS DISTINCT FROM "
            "(to_jsonb(OLD)-'status'-'valid_from'-'valid_until') THEN "
            "RAISE EXCEPTION '文档版本来源不可修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER document_origin BEFORE UPDATE OR DELETE ON knowledge.document_version "
            "FOR EACH ROW EXECUTE FUNCTION knowledge.protect_document_origin()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION content.protect_upload() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION '上传记录不能删除'; END IF; "
            "IF OLD.status<>'Open' OR NEW.status<>'Completed' OR "
            "(to_jsonb(NEW)-'status'-'document_id'-'document_version'-'job_id') "
            "IS DISTINCT FROM "
            "(to_jsonb(OLD)-'status'-'document_id'-'document_version'-'job_id') "
            "THEN RAISE EXCEPTION '上传原始信息不能修改'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER upload_transition BEFORE UPDATE OR DELETE ON content.upload_session "
            "FOR EACH ROW EXECUTE FUNCTION content.protect_upload()"
        )
    )


def downgrade() -> None:
    raise RuntimeError("上传与文档版本记录不允许自动降级")
