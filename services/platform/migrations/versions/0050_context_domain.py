import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0050_context_domain"
down_revision = "0049_desktop_domain"
branch_labels = None
depends_on = None

SCHEMA = "context"

SCOPED_TABLES = (
    "context_grant",
    "data_processing_policy",
    "context_target",
    "terms_document",
    "voice_transcript",
    "command",
)


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def identity_columns(key: str) -> list[sa.Column]:
    return [
        *scope_columns(),
        sa.Column(key, sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    op.create_table(
        "context_grant",
        *identity_columns("context_grant_id"),
        sa.Column("device_session_id", sa.String(36), nullable=False),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("types", postgresql.JSONB(), nullable=False),
        sa.Column("targets", postgresql.JSONB(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("processing_region", sa.String(64), nullable=False),
        sa.Column("retention_policy_id", sa.String(36), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("revocation_ref", sa.String(36)),
        sa.Column("capture_stopped_receipt_ref", sa.String(36)),
        sa.Column("revoke_reason", sa.Text()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "context_grant_id"),
        sa.CheckConstraint(
            "state IN ('Active','Expired','Revoked')", name="context_grant_state"
        ),
        sa.CheckConstraint("version>0", name="context_grant_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "data_processing_policy",
        *identity_columns("policy_id"),
        sa.Column("processing_region", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(128), nullable=False),
        sa.Column("task_retention", sa.String(64), nullable=False),
        sa.Column("audit_retention", sa.String(64), nullable=False),
        sa.Column("personal_memory", sa.String(128), nullable=False),
        sa.Column("export_permission", sa.String(32), nullable=False),
        sa.Column("effective_version", sa.String(64), nullable=False),
        sa.Column("frozen_retention", sa.String(200), nullable=False),
        sa.Column("export_record", sa.String(200), nullable=False),
        sa.Column("region_policy_version", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "policy_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "effective_version",
            name="data_processing_policy_version",
        ),
        sa.CheckConstraint("version>0", name="data_processing_policy_version_pos"),
        schema=SCHEMA,
    )
    op.create_table(
        "context_target",
        *identity_columns("target_id"),
        sa.Column("target_name", sa.String(200), nullable=False),
        sa.Column("target_kind", sa.String(16), nullable=False),
        sa.Column("application", sa.String(128), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "target_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "target_name", name="context_target_name"
        ),
        sa.CheckConstraint(
            "target_kind IN ('window','selection','file','voice')", name="context_target_kind"
        ),
        sa.CheckConstraint("version>0", name="context_target_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "terms_document",
        *identity_columns("terms_id"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("version_label", sa.String(64), nullable=False),
        sa.Column("effective_date", sa.String(32), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "terms_id"),
        sa.CheckConstraint("version>0", name="terms_document_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "voice_transcript",
        *identity_columns("voice_session_id"),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("transcript", sa.Text(), nullable=False),
        sa.Column("target_name", sa.String(200)),
        sa.Column("key_fields", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "voice_session_id"),
        sa.CheckConstraint("version>0", name="voice_transcript_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "operation", "idempotency_key"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "context_grant_principal",
        "context_grant",
        ["environment_id", "organization_id", "principal_id", "state"],
        schema=SCHEMA,
    )
    op.create_index(
        "context_grant_device",
        "context_grant",
        ["environment_id", "organization_id", "device_session_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "voice_transcript_principal",
        "voice_transcript",
        ["environment_id", "organization_id", "principal_id"],
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
    )
    for name in SCOPED_TABLES:
        op.execute(sa.text(f"ALTER TABLE context.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE context.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON context.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def downgrade() -> None:
    raise RuntimeError("内容授权、数据处理策略与语音转写记录不允许自动降级")
