from alembic import op

revision = "0073_identity_source_kind"
down_revision = "0072_case_notification_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "managed_resource_kind_identity", "managed_resource",
        ["environment_id", "organization_id", "resource_id", "resource_kind"], schema="identity",
    )
    op.create_foreign_key(
        "verification_source_resource_kind_fk", "verification_source_revision", "managed_resource",
        ["environment_id", "organization_id", "resource_id", "kind"],
        ["environment_id", "organization_id", "resource_id", "resource_kind"],
        source_schema="identity", referent_schema="identity",
    )


def downgrade() -> None:
    raise RuntimeError("身份核查来源对象类型范围不允许自动降级")
