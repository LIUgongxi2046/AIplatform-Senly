from alembic import op

revision = "0065_adoption_scope_refs"
down_revision = "0064_operations_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    for table in ("adoption_task", "support_item"):
        op.create_foreign_key(
            f"{table}_cohort_scope_fk", table, "adoption_cohort", [*scope, "task_cohort_id"],
            [*scope, "cohort_id"], source_schema="adoption", referent_schema="adoption",
        )


def downgrade() -> None:
    raise RuntimeError("采用范围关联不允许自动降级")
