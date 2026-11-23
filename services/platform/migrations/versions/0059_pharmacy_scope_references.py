from alembic import op

revision = "0059_pharmacy_scope_refs"
down_revision = "0058_supplier_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "pharmacy_task_material_identity", "pharmacy_task", [*scope, "task_id", "material_id"],
        schema="pharmacy",
    )
    op.create_foreign_key(
        "pharmacy_task_material_scope_fk", "pharmacy_task", "pharmacy_material",
        [*scope, "material_id"], [*scope, "material_id"],
        source_schema="pharmacy", referent_schema="pharmacy",
    )
    op.create_foreign_key(
        "pharmacy_review_task_material_scope_fk", "pharmacy_review", "pharmacy_task",
        [*scope, "task_id", "material_id"], [*scope, "task_id", "material_id"],
        source_schema="pharmacy", referent_schema="pharmacy",
    )


def downgrade() -> None:
    raise RuntimeError("药学范围关联不允许自动降级")
