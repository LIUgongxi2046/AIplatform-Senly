import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0007_identity"
down_revision = "0006_runtime_commands"
branch_labels = None
depends_on = None

TABLES = (
    "principal",
    "membership",
    "resource_grant",
    "session",
    "revoked_token",
    "authorization_request",
)


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("identity"))
    op.create_table(
        "principal",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("authentication_version", sa.BigInteger(), nullable=False),
        sa.Column("tokens_valid_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("allowed_client_ids", ARRAY(sa.Text()), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("service_ownership", JSONB()),
        sa.Column("delegations", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "principal_id"),
        sa.UniqueConstraint("environment_id", "issuer", "subject", name="principal_subject"),
        sa.UniqueConstraint(
            "environment_id", "principal_id", "issuer", "subject", name="principal_session_identity"
        ),
        sa.CheckConstraint("kind IN ('EMPLOYEE','SERVICE')", name="principal_kind"),
        sa.CheckConstraint(
            "authentication_version > 0 AND policy_version > 0", name="principal_versions"
        ),
        sa.CheckConstraint("cardinality(allowed_client_ids) >= 1", name="principal_client_ids"),
        sa.CheckConstraint("length(issuer)>0 AND length(subject)>0", name="principal_subject_text"),
        sa.CheckConstraint("jsonb_typeof(delegations)='array'", name="principal_delegations"),
        sa.CheckConstraint(
            "service_ownership IS NULL OR jsonb_typeof(service_ownership)='object'",
            name="principal_service_ownership",
        ),
        schema="identity",
    )
    op.create_table(
        "membership",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "principal_id", "organization_id", "valid_from"),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until>valid_from", name="membership_period"
        ),
        schema="identity",
    )
    op.create_table(
        "resource_grant",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("approval_ref", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "grant_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("valid_until>valid_from", name="grant_period"),
        sa.CheckConstraint("length(action)>0 AND length(purpose)>0", name="grant_action_purpose"),
        schema="identity",
    )
    op.create_index(
        "resource_grant_subject",
        "resource_grant",
        ["environment_id", "principal_id", "organization_id", "resource_id"],
        schema="identity",
    )
    op.create_table(
        "session",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("session_digest", sa.CHAR(64), nullable=False),
        sa.Column("csrf_digest", sa.CHAR(64), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("authentication_version", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "session_digest"),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id", "issuer", "subject"],
            [
                "identity.principal.environment_id",
                "identity.principal.principal_id",
                "identity.principal.issuer",
                "identity.principal.subject",
            ],
        ),
        sa.CheckConstraint("session_digest ~ '^[a-f0-9]{64}$'", name="session_digest"),
        sa.CheckConstraint("csrf_digest ~ '^[a-f0-9]{64}$'", name="session_csrf_digest"),
        sa.CheckConstraint("authentication_version>0", name="session_authentication_version"),
        sa.CheckConstraint("expires_at>created_at", name="session_period"),
        schema="identity",
    )
    op.create_index(
        "session_principal", "session", ["environment_id", "principal_id"], schema="identity"
    )
    op.create_table(
        "revoked_token",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("token_digest", sa.CHAR(64), nullable=False),
        sa.Column(
            "revoked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "issuer", "token_digest"),
        sa.CheckConstraint("token_digest ~ '^[a-f0-9]{64}$'", name="revoked_token_digest"),
        schema="identity",
    )
    op.create_table(
        "authorization_request",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("state_digest", sa.CHAR(64), nullable=False),
        sa.Column("binding_digest", sa.CHAR(64), nullable=False),
        sa.Column("key_version", sa.Uuid(), nullable=False),
        sa.Column("cipher_nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "state_digest"),
        sa.CheckConstraint("state_digest ~ '^[a-f0-9]{64}$'", name="authorization_state_digest"),
        sa.CheckConstraint(
            "binding_digest ~ '^[a-f0-9]{64}$'", name="authorization_binding_digest"
        ),
        sa.CheckConstraint("octet_length(cipher_nonce)=12", name="authorization_cipher_nonce"),
        sa.CheckConstraint("octet_length(ciphertext)>=16", name="authorization_ciphertext"),
        schema="identity",
    )
    op.create_index(
        "authorization_expiry",
        "authorization_request",
        ["environment_id", "expires_at"],
        schema="identity",
    )
    scope = "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid"
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE identity.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE identity.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY identity_scope ON identity.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="identity")
    op.execute(sa.schema.DropSchema("identity"))
