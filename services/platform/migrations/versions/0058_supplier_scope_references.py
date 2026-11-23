from alembic import op

revision = "0058_supplier_scope_refs"
down_revision = "0057_opportunity_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "supplier_material_supplier_identity", "supplier_material",
        [*scope, "supplier_id", "material_id"], schema="suppliers",
    )
    op.create_foreign_key(
        "supplier_material_profile_scope_fk", "supplier_material", "supplier_profile",
        [*scope, "supplier_id"], [*scope, "supplier_id"],
        source_schema="suppliers", referent_schema="suppliers",
    )
    for table in ("supplier_review", "supplier_submission"):
        op.create_foreign_key(
            f"{table}_material_scope_fk", table, "supplier_material",
            [*scope, "supplier_id", "material_id"], [*scope, "supplier_id", "material_id"],
            source_schema="suppliers", referent_schema="suppliers",
        )


def downgrade() -> None:
    raise RuntimeError("供应商范围关联不允许自动降级")
