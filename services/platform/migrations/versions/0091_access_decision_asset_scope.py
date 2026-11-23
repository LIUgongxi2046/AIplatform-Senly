import sqlalchemy as sa
from alembic import op

revision = "0091_access_decision_assets"
down_revision = "0090_access_grant_decision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "access_grant_decision",
        sa.Column(
            "asset_environment_id", sa.Uuid(), sa.Computed("environment_id::uuid", persisted=True)
        ),
        schema="tooling",
    )
    op.add_column(
        "access_grant_decision",
        sa.Column(
            "asset_organization_id", sa.Uuid(), sa.Computed("organization_id::uuid", persisted=True)
        ),
        schema="tooling",
    )
    for name, reference in (
        ("access_decision_permission_asset_fk", "permission_ref"),
        ("access_decision_separation_asset_fk", "separation_ref"),
    ):
        op.create_foreign_key(
            name,
            "access_grant_decision",
            "revision",
            ["asset_environment_id", "asset_organization_id", reference],
            ["environment_id", "organization_id", "asset_revision_id"],
            source_schema="tooling",
            referent_schema="assets",
        )


def downgrade() -> None:
    raise RuntimeError("访问授权原审批资产关联不能自动降级")
