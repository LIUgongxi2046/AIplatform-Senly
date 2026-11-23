from alembic import op

revision = "0064_operations_scope_refs"
down_revision = "0063_tooling_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "inventory_exception_scope_identity", "inventory_exception", [*scope, "case_id"],
        schema="operations",
    )
    op.create_unique_constraint(
        "recommendation_case_revision_identity", "inventory_recommendation",
        [*scope, "case_id", "recommendation_id", "revision"], schema="operations",
    )
    op.create_foreign_key(
        "recommendation_case_scope_fk", "inventory_recommendation", "inventory_exception",
        [*scope, "case_id"], [*scope, "case_id"],
        source_schema="operations", referent_schema="operations",
    )
    op.create_foreign_key(
        "approval_recommendation_scope_fk", "approval_application", "inventory_recommendation",
        [*scope, "case_id", "recommendation_id", "recommendation_revision"],
        [*scope, "case_id", "recommendation_id", "revision"],
        source_schema="operations", referent_schema="operations",
    )


def downgrade() -> None:
    raise RuntimeError("经营范围关联不允许自动降级")
