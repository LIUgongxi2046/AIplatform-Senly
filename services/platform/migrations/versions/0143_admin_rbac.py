import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0143_admin_rbac"
down_revision = "0142_data_product_revisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_role",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("workbenches", JSONB(), nullable=False),
        sa.Column("actions", JSONB(), nullable=False),
        sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "role_id"),
        sa.UniqueConstraint("environment_id", "code", name="admin_role_code_unique"),
        sa.CheckConstraint("jsonb_typeof(workbenches)='array'", name="admin_role_workbenches"),
        sa.CheckConstraint("jsonb_typeof(actions)='array'", name="admin_role_actions"),
        schema="identity",
    )
    op.create_table(
        "admin_user_binding",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("role_ids", JSONB(), nullable=False),
        sa.Column("extra_actions", JSONB(), nullable=False),
        sa.Column("password_scrypt", sa.Text(), nullable=True),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "principal_id"),
        sa.UniqueConstraint("environment_id", "subject", name="admin_user_binding_subject"),
        sa.CheckConstraint("jsonb_typeof(role_ids)='array'", name="admin_user_role_ids"),
        sa.CheckConstraint(
            "jsonb_typeof(extra_actions)='array'", name="admin_user_extra_actions"
        ),
        schema="identity",
    )
    scope = "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid"
    for name in ("admin_role", "admin_user_binding"):
        op.execute(sa.text(f"ALTER TABLE identity.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE identity.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY identity_scope ON identity.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )
        op.execute(
            sa.text(
                f"DO $$ BEGIN "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_c08_identity') THEN "
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON identity.{name} TO senly_c08_identity; "
                f"END IF; "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='senly_fr12_identity') THEN "
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON identity.{name} TO senly_fr12_identity; "
                f"END IF; END $$;"
            )
        )


def downgrade() -> None:
    for name in ("admin_user_binding", "admin_role"):
        op.drop_table(name, schema="identity")
