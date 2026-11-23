from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(schema="assets")

content = Table(
    "content",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("content_id", Uuid, primary_key=True),
    Column("kind", String(32), nullable=False),
    Column("schema_version", String(32), nullable=False),
    Column("schema_ref", String(256), nullable=False),
    Column("content", JSONB, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column[UUID]("created_by", Uuid, nullable=False),
    CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="content_checksum"),
    CheckConstraint("jsonb_typeof(content)='object'", name="content_object"),
)

revision = Table(
    "revision",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("asset_revision_id", Uuid, primary_key=True),
    Column[UUID]("asset_id", Uuid, nullable=False),
    Column("revision", BigInteger, nullable=False),
    Column[UUID]("project_id", Uuid),
    Column("kind", String(32), nullable=False),
    Column("schema_version", String(32), nullable=False),
    Column[UUID]("content_ref", Uuid, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("review_state", String(24), nullable=False),
    Column[UUID]("review_ref", Uuid),
    Column[UUID]("evaluation_ref", Uuid),
    Column[UUID]("manifest_ref", Uuid),
    Column("version", BigInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column[UUID]("created_by", Uuid, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("environment_id", "organization_id", "asset_id", "revision"),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "content_ref"],
        [
            "assets.content.environment_id",
            "assets.content.organization_id",
            "assets.content.content_id",
        ],
    ),
    CheckConstraint("revision > 0 AND version > 0", name="revision_positive_versions"),
    CheckConstraint("updated_at>=created_at", name="revision_times"),
    CheckConstraint(
        "status IN ('Draft','Validating','ReviewPending','Published','Disabled')",
        name="revision_status",
    ),
    CheckConstraint(
        "review_state IN ('Draft','PendingReview','Approved','Rejected')",
        name="revision_review_state",
    ),
    CheckConstraint(
        "status <> 'Published' OR (review_state = 'Approved' AND review_ref IS NOT NULL "
        "AND evaluation_ref IS NOT NULL AND manifest_ref IS NOT NULL)",
        name="revision_published_evidence",
    ),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "evaluation_ref", "asset_revision_id", "checksum"],
        [
            "assets.validation.environment_id",
            "assets.validation.organization_id",
            "assets.validation.validation_id",
            "assets.validation.asset_revision_id",
            "assets.validation.checksum",
        ],
        name="revision_evaluation_content",
    ),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "review_ref", "asset_revision_id"],
        [
            "assets.decision.environment_id",
            "assets.decision.organization_id",
            "assets.decision.decision_id",
            "assets.decision.asset_revision_id",
        ],
        name="revision_review_ref",
    ),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "manifest_ref", "asset_revision_id"],
        [
            "assets.decision.environment_id",
            "assets.decision.organization_id",
            "assets.decision.decision_id",
            "assets.decision.asset_revision_id",
        ],
        name="revision_manifest_ref",
    ),
)

validation = Table(
    "validation",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("validation_id", Uuid, primary_key=True),
    Column[UUID]("asset_revision_id", Uuid, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("checks", JSONB, nullable=False),
    Column("dependency_versions", JSONB, nullable=False),
    Column("passed", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column[UUID]("created_by", Uuid, nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "validation_id",
        "asset_revision_id",
        "checksum",
        name="validation_revision_content",
    ),
    CheckConstraint(
        "jsonb_typeof(checks)='array' AND jsonb_array_length(checks)>0 AND "
        "jsonb_typeof(dependency_versions)='array'",
        name="validation_checks",
    ),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "asset_revision_id"],
        [
            "assets.revision.environment_id",
            "assets.revision.organization_id",
            "assets.revision.asset_revision_id",
        ],
    ),
)

decision = Table(
    "decision",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("decision_id", Uuid, primary_key=True),
    Column[UUID]("asset_revision_id", Uuid, nullable=False),
    Column("operation", String(32), nullable=False),
    Column[UUID]("actor_id", Uuid, nullable=False),
    Column("expected_version", BigInteger, nullable=False),
    Column("reason", String(2000), nullable=False),
    Column("evidence_refs", JSONB, nullable=False),
    Column[UUID]("evaluation_ref", Uuid),
    Column("dependency_versions", JSONB, nullable=False),
    Column("details", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "environment_id",
        "organization_id",
        "decision_id",
        "asset_revision_id",
        name="decision_revision",
    ),
    CheckConstraint(
        "operation IN ('asset_revision.submit','asset_revision.review',"
        "'asset_revision.publish','asset_revision.disable') AND expected_version>0",
        name="decision_operation",
    ),
    ForeignKeyConstraint(
        ["environment_id", "organization_id", "asset_revision_id"],
        [
            "assets.revision.environment_id",
            "assets.revision.organization_id",
            "assets.revision.asset_revision_id",
        ],
    ),
)

command = Table(
    "command",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("principal_id", Uuid, primary_key=True),
    Column("operation", String(128), primary_key=True),
    Column("idempotency_key", String(128), primary_key=True),
    Column("request_digest", String(64), nullable=False),
    Column[UUID]("resource_id", Uuid, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("request_digest ~ '^[a-f0-9]{64}$'", name="command_digest"),
)

delivery = Table(
    "delivery",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("delivery_id", Uuid, primary_key=True),
    Column("origin_kind", String(32), nullable=False),
    Column[UUID]("origin_resource_id", Uuid, nullable=False),
    Column("origin_revision", BigInteger, nullable=False),
    Column[UUID]("artifact_id", Uuid, nullable=False),
    Column("artifact_version", BigInteger, nullable=False),
    Column[UUID]("run_id", Uuid, nullable=False),
    Column[UUID]("receiver_id", Uuid, nullable=False),
    Column("purpose", String(128), nullable=False),
    Column("status", String(24), nullable=False),
    Column("result_state", String(24), nullable=False),
    Column("source_receipt_ref", String(1024)),
    Column("delivered_at", DateTime(timezone=True)),
    Column("received_at", DateTime(timezone=True)),
    Column[UUID]("received_by", Uuid),
    Column[UUID]("decision_ref", Uuid),
    Column("evidence_refs", JSON, nullable=False),
    Column("reason", String(2000)),
    Column("result_ref", String(1024)),
    Column("error", JSON),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column[UUID]("created_by", Uuid, nullable=False),
    Column("version", BigInteger, nullable=False),
    CheckConstraint(
        "origin_kind IN ('SKILL','CONTEXT_PROFILE','ARTIFACT')", name="delivery_origin_kind"
    ),
    CheckConstraint(
        "status IN ('Pending','Delivered','Received','Rejected','Failed','Unknown')",
        name="delivery_status",
    ),
    CheckConstraint("result_state IN ('Known','Unknown')", name="delivery_result_state"),
    CheckConstraint(
        "origin_revision>0 AND artifact_version>0 AND version>0", name="delivery_versions"
    ),
    CheckConstraint("length(purpose)>0", name="delivery_purpose"),
)

Index(
    "content_directory",
    content.c.environment_id,
    content.c.organization_id,
    content.c.kind,
    content.c.created_at,
    content.c.content_id,
)
Index(
    "revision_directory",
    revision.c.environment_id,
    revision.c.organization_id,
    revision.c.kind,
    revision.c.status,
    revision.c.created_at,
    revision.c.asset_revision_id,
)

artifact_version = Table(
    "artifact_version",
    metadata,
    Column[UUID]("environment_id", Uuid, primary_key=True),
    Column[UUID]("organization_id", Uuid, primary_key=True),
    Column[UUID]("artifact_id", Uuid, primary_key=True),
    Column("artifact_version", BigInteger, primary_key=True),
    Column[UUID]("asset_revision_id", Uuid, nullable=False),
    Column[UUID]("object_ref", Uuid, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("media_type", String(128), nullable=False),
    Column[UUID]("source_run_id", Uuid, nullable=False),
    Column[UUID]("template_ref", Uuid),
    Column("source_refs", JSONB, nullable=False),
    Column("purpose", String(128), nullable=False),
    Column[UUID]("retention_policy_id", Uuid, nullable=False),
    Column[UUID]("license_ref", Uuid, nullable=False),
    Column[UUID]("owner_id", Uuid, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column[UUID]("created_by", Uuid, nullable=False),
    UniqueConstraint(
        "environment_id", "organization_id", "asset_revision_id", name="artifact_revision"
    ),
    CheckConstraint("artifact_version>0", name="artifact_version_positive"),
    CheckConstraint("checksum ~ '^[a-f0-9]{64}$'", name="artifact_checksum"),
)
