import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0009_identity_session_scope"
down_revision = "0008_runtime_wait_policy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("membership", sa.Column("membership_id", sa.Uuid()), schema="identity")
    op.add_column("membership", sa.Column("position_id", sa.Uuid()), schema="identity")
    op.add_column("membership", sa.Column("role_ids", ARRAY(sa.Uuid())), schema="identity")
    op.create_unique_constraint(
        "membership_scope_identity",
        "membership",
        ["environment_id", "principal_id", "membership_id", "organization_id", "position_id"],
        schema="identity",
    )
    op.create_check_constraint(
        "membership_role_values",
        "membership",
        "role_ids IS NULL OR array_position(role_ids,NULL) IS NULL",
        schema="identity",
    )
    op.add_column(
        "session",
        sa.Column("scope_version", sa.BigInteger(), nullable=False, server_default="0"),
        schema="identity",
    )
    op.create_check_constraint(
        "session_scope_version", "session", "scope_version>=0", schema="identity"
    )
    op.create_unique_constraint(
        "session_scope_identity",
        "session",
        ["environment_id", "session_digest", "principal_id"],
        schema="identity",
    )
    op.create_table(
        "session_scope",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("session_digest", sa.CHAR(64), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("scope_version", sa.BigInteger(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("position_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("policy_version", sa.BigInteger(), nullable=False),
        sa.Column("selected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "session_digest"),
        sa.UniqueConstraint("environment_id", "scope_id", name="session_scope_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "session_digest", "principal_id"],
            [
                "identity.session.environment_id",
                "identity.session.session_digest",
                "identity.session.principal_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id", "membership_id", "organization_id", "position_id"],
            [
                "identity.membership.environment_id",
                "identity.membership.principal_id",
                "identity.membership.membership_id",
                "identity.membership.organization_id",
                "identity.membership.position_id",
            ],
        ),
        sa.CheckConstraint("scope_version>0 AND policy_version>0", name="session_scope_versions"),
        sa.CheckConstraint("length(btrim(purpose))>0", name="session_scope_purpose"),
        sa.CheckConstraint("expires_at>selected_at", name="session_scope_period"),
        schema="identity",
    )
    op.create_index(
        "session_scope_principal",
        "session_scope",
        ["environment_id", "principal_id"],
        schema="identity",
    )
    op.create_table(
        "command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("session_digest", sa.CHAR(64), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation_id", "client_key"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "session_digest", "principal_id"],
            [
                "identity.session.environment_id",
                "identity.session.session_digest",
                "identity.session.principal_id",
            ],
        ),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="command_request_hash"),
        sa.CheckConstraint("session_digest ~ '^[a-f0-9]{64}$'", name="command_session_digest"),
        sa.CheckConstraint(
            "length(btrim(operation_id))>0 AND length(btrim(client_key))>0",
            name="command_key_lengths",
        ),
        sa.CheckConstraint("jsonb_typeof(result)='object'", name="command_result_object"),
        schema="identity",
    )
    scope = "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid"
    for table in ("session_scope", "command"):
        op.execute(sa.text(f"ALTER TABLE identity.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE identity.{table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY identity_scope ON identity.{table} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.reject_command_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'identity command is immutable'; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER identity_command_immutable BEFORE UPDATE OR DELETE ON identity.command "
            "FOR EACH ROW EXECUTE FUNCTION identity.reject_command_mutation()"
        )
    )


def downgrade() -> None:
    raise RuntimeError("身份会话范围及原命令不支持逆向迁移")
