import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049_desktop_domain"
down_revision = "0048_ontology_domain"
branch_labels = None
depends_on = None

SCHEMA = "desktop"

SCOPED_TABLES = ("desktop_session", "assistant_settings", "client_release", "command")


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
        "desktop_session",
        *identity_columns("desktop_session_id"),
        sa.Column("device_id", sa.String(36), nullable=False),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("os_session_id", sa.String(200), nullable=False),
        sa.Column("target_account_ref", sa.String(36)),
        sa.Column("scope_ref", sa.String(36), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("run_ids", postgresql.JSONB(), nullable=False),
        sa.Column("review_ref", sa.String(36)),
        sa.Column("retention_policy_id", sa.String(36), nullable=False),
        sa.Column("target_application_ref", sa.String(36)),
        sa.Column("outcome", sa.String(16)),
        sa.Column("review_state", sa.String(16)),
        sa.Column("draft_state", sa.String(16)),
        sa.Column("question_ref", sa.Text()),
        sa.Column("guidance_timeline_ref", sa.Text()),
        sa.Column("draft_snapshot_ref", sa.Text()),
        sa.Column("revoke_reason", sa.Text()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "desktop_session_id"),
        sa.CheckConstraint(
            "state IN ('Authenticated','Locked','SignedOut','Revoked')",
            name="desktop_session_state",
        ),
        sa.CheckConstraint("version>0", name="desktop_session_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "assistant_settings",
        *identity_columns("principal_id"),
        sa.Column("shortcut_key", sa.String(64), nullable=False),
        sa.Column("tray_entry", sa.Boolean(), nullable=False),
        sa.Column("floating_entry", sa.Boolean(), nullable=False),
        sa.Column("voice_input", sa.Boolean(), nullable=False),
        sa.Column("voice_output", sa.Boolean(), nullable=False),
        sa.Column("default_authorization", sa.Boolean(), nullable=False),
        sa.Column("quiet_period", sa.String(64), nullable=False),
        sa.Column("lock_screen_hide", sa.Boolean(), nullable=False),
        sa.Column("auto_read", sa.Boolean(), nullable=False),
        sa.Column("continuous_listening", sa.Boolean(), nullable=False),
        sa.Column("reading_speed", sa.String(16), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "principal_id"),
        sa.CheckConstraint("version>0", name="assistant_settings_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "client_release",
        *identity_columns("release_id"),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("client_version", sa.String(64)),
        sa.Column("architecture", sa.String(64)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("signer", sa.String(200)),
        sa.Column("checksum", sa.String(64)),
        sa.Column("install_doc_ref", sa.Text()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "release_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "platform", name="client_release_platform"
        ),
        sa.CheckConstraint(
            "state IN ('Pending','Available','Revoked')", name="client_release_state"
        ),
        sa.CheckConstraint("version>0", name="client_release_version"),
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
        "desktop_session_principal",
        "desktop_session",
        ["environment_id", "organization_id", "principal_id", "state"],
        schema=SCHEMA,
    )
    op.create_index(
        "desktop_session_device",
        "desktop_session",
        ["environment_id", "organization_id", "device_id"],
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'') AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
    )
    for name in SCOPED_TABLES:
        op.execute(sa.text(f"ALTER TABLE desktop.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE desktop.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON desktop.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def downgrade() -> None:
    raise RuntimeError("桌面会话、助手设置与客户端发布记录不允许自动降级")
