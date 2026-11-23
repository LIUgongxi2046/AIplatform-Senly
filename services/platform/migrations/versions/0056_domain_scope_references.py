from alembic import op

revision = "0056_domain_scope_references"
down_revision = "0055_identity_directory_export"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "adoption_cohort_identity", "adoption_cohort",
        ["environment_id", "organization_id", "cohort_id"], schema="adoption",
    )
    for schema, child, column, parent, parent_column in (
        ("acceptance", "verification_item", "acceptance_id", "acceptance", "acceptance_id"),
        ("acceptance", "handover", "acceptance_id", "acceptance", "acceptance_id"),
        ("adoption", "value_record", "task_cohort_id", "adoption_cohort", "cohort_id"),
        ("data", "sync_batch", "source_id", "source_connection", "source_id"),
        ("data", "sync_evidence", "batch_id", "sync_batch", "batch_id"),
        ("data", "sync_rejection", "batch_id", "sync_batch", "batch_id"),
    ):
        op.create_foreign_key(
            f"{child}_{column}_scope_fk", child, parent,
            ["environment_id", "organization_id", column],
            ["environment_id", "organization_id", parent_column],
            source_schema=schema, referent_schema=schema,
            deferrable=child in ("sync_evidence", "sync_rejection"),
            initially="DEFERRED" if child in ("sync_evidence", "sync_rejection") else None,
        )


def downgrade() -> None:
    raise RuntimeError("领域范围关联不允许自动降级")
