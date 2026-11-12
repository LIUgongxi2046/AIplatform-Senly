import sqlalchemy as sa
from alembic import op

revision = "0010_identity_membership_rows"
down_revision = "0009_identity_session_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "membership",
        sa.Column(
            "membership_row_id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        schema="identity",
    )
    primary_key = sa.inspect(op.get_bind()).get_pk_constraint("membership", schema="identity")
    if primary_key["name"] is None:
        raise ValueError("任职表缺少当前主键名称")
    op.drop_constraint(primary_key["name"], "membership", type_="primary", schema="identity")
    op.create_primary_key(
        "membership_pkey",
        "membership",
        ["environment_id", "principal_id", "membership_row_id"],
        schema="identity",
    )
    op.create_unique_constraint(
        "membership_business_identity",
        "membership",
        ["environment_id", "principal_id", "membership_id"],
        schema="identity",
    )
    op.create_index(
        "membership_legacy_identity",
        "membership",
        ["environment_id", "principal_id", "organization_id", "valid_from"],
        unique=True,
        postgresql_where=sa.text("membership_id IS NULL AND position_id IS NULL"),
        schema="identity",
    )
    op.create_index(
        "membership_position_identity",
        "membership",
        ["environment_id", "principal_id", "organization_id", "position_id", "valid_from"],
        unique=True,
        postgresql_where=sa.text("membership_id IS NULL AND position_id IS NOT NULL"),
        schema="identity",
    )


def downgrade() -> None:
    raise RuntimeError("多任职记录不支持逆向迁移")
