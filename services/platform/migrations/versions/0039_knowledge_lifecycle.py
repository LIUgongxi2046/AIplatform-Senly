import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0039_knowledge_lifecycle"
down_revision = "0038_model_export_authority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS knowledge"))
    op.create_table(
        "document",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("owner_name", sa.String(128), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(128), nullable=False),
        sa.Column("department_id", sa.Uuid()),
        sa.Column("department_label", sa.String(128), nullable=False),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("folder", sa.String(128), nullable=False),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("parse_state", sa.String(16), nullable=False),
        sa.Column("index_state", sa.String(16), nullable=False),
        sa.Column("current_revision", sa.BigInteger(), nullable=False),
        sa.Column("published_revision", sa.BigInteger()),
        sa.Column("source_name", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("source_locator", sa.String(512), nullable=False),
        sa.Column("source_import_id", sa.Uuid()),
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("search_enabled", sa.Boolean(), nullable=False),
        sa.Column("download_enabled", sa.Boolean(), nullable=False),
        sa.Column("allowed_roles", sa.String(512), nullable=False, server_default="运营岗位，运营主管"),
        sa.Column("license_text", sa.String(256), nullable=False, server_default="企业内部使用"),
        sa.Column("acl_policy_ref", sa.Uuid(), nullable=False),
        sa.Column("license_ref", sa.Uuid(), nullable=False),
        sa.Column("retention_policy_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "doc_id"),
        sa.CheckConstraint("scope IN ('PERSONAL','ENTERPRISE')", name="document_scope"),
        sa.CheckConstraint(
            "status IN ('Draft','Submitted','Approved','Indexing','Published',"
            "'Rejected','Revoked','Deleted','Failed')",
            name="document_status",
        ),
        sa.CheckConstraint(
            "review_state IN ('Draft','PendingReview','Approved','Rejected')",
            name="document_review_state",
        ),
        sa.CheckConstraint(
            "parse_state IN ('Pending','Ready','Failed','Unknown')", name="document_parse_state"
        ),
        sa.CheckConstraint(
            "index_state IN ('NotStarted','Building','Ready','Failed','Unknown')",
            name="document_index_state",
        ),
        sa.CheckConstraint(
            "current_revision>0 AND (published_revision IS NULL OR published_revision>0)",
            name="document_revision_positive",
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until>valid_from",
            name="document_validity_order",
        ),
        sa.CheckConstraint(
            "length(title)>0 AND length(category)>0 AND length(owner_name)>0 "
            "AND length(department_label)>0 AND length(folder)>0",
            name="document_text_fields",
        ),
        schema="knowledge",
    )
    op.create_index(
        "document_scope",
        "document",
        ["environment_id", "organization_id", "scope", "status", "updated_at"],
        schema="knowledge",
    )
    op.create_index(
        "document_owner",
        "document",
        ["environment_id", "organization_id", "owner_id", "updated_at"],
        schema="knowledge",
    )
    op.create_table(
        "document_revision",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(128), nullable=False),
        sa.Column("department_id", sa.Uuid()),
        sa.Column("department_label", sa.String(128), nullable=False),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("folder", sa.String(128), nullable=False),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("source_name", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("source_locator", sa.String(512), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "doc_id", "revision"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "doc_id"],
            [
                "knowledge.document.environment_id",
                "knowledge.document.organization_id",
                "knowledge.document.doc_id",
            ],
            name="document_revision_document",
        ),
        sa.CheckConstraint("revision>0", name="document_revision_positive"),
        schema="knowledge",
    )
    op.create_table(
        "submission",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("snapshot_version", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(128), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("source_name", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("source_locator", sa.String(512), nullable=False),
        sa.Column("audience", sa.String(32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=False),
        sa.Column("purpose", sa.String(2000), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=False),
        sa.Column("submitted_by_name", sa.String(128), nullable=False),
        sa.Column("department_label", sa.String(128), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("reviewer_id", sa.Uuid()),
        sa.Column("review_decision", sa.String(16)),
        sa.Column("review_reason", sa.String(2000)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("published_doc_id", sa.Uuid()),
        sa.Column("published_revision", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "submission_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "doc_id"],
            [
                "knowledge.document.environment_id",
                "knowledge.document.organization_id",
                "knowledge.document.doc_id",
            ],
            name="submission_document",
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','returned','withdrawn')", name="submission_status"
        ),
        sa.CheckConstraint(
            "doc_revision>0 AND snapshot_version>0 AND effective_until>=effective_from",
            name="submission_versions",
        ),
        sa.CheckConstraint(
            "review_decision IS NULL OR review_decision IN ('approve','return')",
            name="submission_decision",
        ),
        schema="knowledge",
    )
    op.create_index(
        "submission_queue",
        "submission",
        ["environment_id", "organization_id", "status", "submitted_at"],
        schema="knowledge",
    )
    op.create_index(
        "submission_owner",
        "submission",
        ["environment_id", "organization_id", "submitted_by", "submitted_at"],
        schema="knowledge",
    )
    op.create_table(
        "review",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "review_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "submission_id"],
            [
                "knowledge.submission.environment_id",
                "knowledge.submission.organization_id",
                "knowledge.submission.submission_id",
            ],
            name="review_submission",
        ),
        sa.CheckConstraint("decision IN ('approve','return')", name="review_decision"),
        schema="knowledge",
    )
    op.create_table(
        "submission_event",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("detail", sa.String(2000), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("actor_name", sa.String(128), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "submission_id", "ordinal"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "submission_id"],
            [
                "knowledge.submission.environment_id",
                "knowledge.submission.organization_id",
                "knowledge.submission.submission_id",
            ],
            name="submission_event_submission",
        ),
        sa.CheckConstraint("ordinal>=0", name="submission_event_ordinal"),
        schema="knowledge",
    )
    op.create_table(
        "chunk",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("section_path", JSONB(), nullable=False),
        sa.Column("locator", JSONB(), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("parser_version", sa.String(100), nullable=False),
        sa.Column("chunker_version", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "chunk_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "doc_id",
            "doc_revision",
            "chunker_version",
            "ordinal",
            name="chunk_ordinal",
        ),
        sa.CheckConstraint(
            "doc_revision>0 AND ordinal>=0 AND checksum ~ '^[a-f0-9]{64}$'", name="chunk_fields"
        ),
        schema="knowledge",
    )
    op.create_index(
        "chunk_document",
        "chunk",
        ["environment_id", "organization_id", "doc_id", "doc_revision"],
        schema="knowledge",
    )
    op.create_table(
        "index_manifest",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("profile_version", sa.String(100), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "manifest_id"),
        sa.CheckConstraint("state IN ('Building','Ready','Failed')", name="index_manifest_state"),
        sa.CheckConstraint("doc_revision>0 AND chunk_count>=0", name="index_manifest_fields"),
        schema="knowledge",
    )
    op.create_index(
        "index_manifest_document",
        "index_manifest",
        ["environment_id", "organization_id", "doc_id", "created_at"],
        schema="knowledge",
    )
    op.create_table(
        "import_record",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("collection", sa.String(128), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_ref", sa.String(256), nullable=False),
        sa.Column("source_version", sa.String(256), nullable=False),
        sa.Column("owner_label", sa.String(128), nullable=False),
        sa.Column("organization_scope", sa.String(256), nullable=False),
        sa.Column("license", sa.String(256), nullable=False),
        sa.Column("region", sa.String(128), nullable=False),
        sa.Column("file_name", sa.String(256), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("content", sa.Text()),
        sa.Column("matrix", JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "import_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "source_ref",
            "source_version",
            name="import_source_version",
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Parsing','Ready','Failed','Linked')", name="import_status"
        ),
        schema="knowledge",
    )
    op.create_table(
        "parse_task",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("parser", sa.String(100), nullable=False),
        sa.Column("result_ref", sa.String(256)),
        sa.Column("error_message", sa.String(2000)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "task_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "import_id"],
            [
                "knowledge.import_record.environment_id",
                "knowledge.import_record.organization_id",
                "knowledge.import_record.import_id",
            ],
            name="parse_task_import",
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Running','Ready','Failed','Cancelled')", name="parse_task_status"
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name="parse_task_progress"),
        schema="knowledge",
    )
    op.create_index(
        "parse_task_import_created",
        "parse_task",
        ["environment_id", "organization_id", "import_id", "created_at"],
        schema="knowledge",
    )
    op.create_table(
        "pipeline",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("config", JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "pipeline_id"),
        sa.CheckConstraint("doc_revision>0", name="pipeline_revision"),
        schema="knowledge",
    )
    op.create_table(
        "compilation",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("compilation_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("format", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "compilation_id"),
        sa.CheckConstraint(
            "doc_revision>0 AND checksum ~ '^[a-f0-9]{64}$'", name="compilation_fields"
        ),
        schema="knowledge",
    )
    op.create_table(
        "favorite",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "principal_id", "doc_id"),
        schema="knowledge",
    )
    op.create_table(
        "version_conflict",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("conflict_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("base_version", sa.String(64), nullable=False),
        sa.Column("incoming_version", sa.String(64), nullable=False),
        sa.Column("published_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("resolution", sa.String(32)),
        sa.Column("reason", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_by", sa.Uuid()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "conflict_id"),
        sa.CheckConstraint(
            "status IN ('Open','DraftKept','PublishedKept','Resolved')", name="conflict_status"
        ),
        sa.CheckConstraint(
            "resolution IS NULL OR resolution IN ('DraftKept','PublishedKept')",
            name="conflict_resolution",
        ),
        schema="knowledge",
    )
    op.create_table(
        "command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.CHAR(64), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation", "idempotency_key"
        ),
        sa.CheckConstraint("request_digest ~ '^[a-f0-9]{64}$'", name="command_digest"),
        schema="knowledge",
    )
    op.create_table(
        "consumer_receipt",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("propagation_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_ref", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("detail", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "propagation_id", "consumer_ref"
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Restricted','Deleted','Retained','Failed','Unknown')",
            name="consumer_receipt_status",
        ),
        schema="knowledge",
    )
    op.create_table(
        "tombstone",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("tombstone_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("policy_ref", sa.Uuid(), nullable=False),
        sa.Column("propagation_result", sa.String(256), nullable=False),
        sa.Column("deleted_by", sa.Uuid(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "tombstone_id"),
        schema="knowledge",
    )
    op.create_table(
        "reference_record",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("reference_id", sa.Uuid(), nullable=False),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("doc_revision", sa.BigInteger(), nullable=False),
        sa.Column("chunk_id", sa.Uuid()),
        sa.Column("checksum", sa.CHAR(64), nullable=False),
        sa.Column("locator", JSONB(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("consumer_ref", sa.Uuid(), nullable=False),
        sa.Column("consumer_label", sa.String(128), nullable=False),
        sa.Column("used_by", sa.Uuid(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "reference_id"),
        sa.CheckConstraint(
            "doc_revision>0 AND checksum ~ '^[a-f0-9]{64}$'", name="reference_fields"
        ),
        schema="knowledge",
    )
    op.create_index(
        "reference_document",
        "reference_record",
        ["environment_id", "organization_id", "doc_id", "used_at"],
        schema="knowledge",
    )

    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    scoped = (
        "document",
        "document_revision",
        "submission",
        "review",
        "submission_event",
        "chunk",
        "index_manifest",
        "import_record",
        "parse_task",
        "pipeline",
        "compilation",
        "favorite",
        "version_conflict",
        "command",
        "consumer_receipt",
        "tombstone",
        "reference_record",
    )
    for name in scoped:
        op.execute(sa.text(f"ALTER TABLE knowledge.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE knowledge.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON knowledge.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION knowledge.reject_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION '知识记录不可修改'; END $$"
        )
    )
    for name in (
        "document_revision",
        "review",
        "submission_event",
        "command",
        "consumer_receipt",
        "tombstone",
        "reference_record",
    ):
        op.execute(
            sa.text(
                f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON knowledge.{name} "
                "FOR EACH ROW EXECUTE FUNCTION knowledge.reject_mutation()"
            )
        )


def downgrade() -> None:
    raise RuntimeError("知识生命周期记录不允许自动降级")
