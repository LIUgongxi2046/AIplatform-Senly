from alembic import op

revision = "0061_data_scope_refs"
down_revision = "0060_fulfillment_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "sync_batch_source_identity", "sync_batch", [*scope, "source_id", "batch_id"],
        schema="data",
    )
    for table in ("source_quality_rule", "data_consumer", "data_table"):
        op.create_foreign_key(
            f"{table}_source_scope_fk", table, "source_connection", [*scope, "source_id"],
            [*scope, "source_id"], source_schema="data", referent_schema="data",
        )
    for table in ("sync_checkpoint", "structure_change"):
        op.create_foreign_key(
            f"{table}_batch_scope_fk", table, "sync_batch", [*scope, "source_id", "batch_id"],
            [*scope, "source_id", "batch_id"], source_schema="data", referent_schema="data",
        )
    for table in ("data_record", "data_table_candidate"):
        op.create_foreign_key(
            f"{table}_table_scope_fk", table, "data_table", [*scope, "table_id"],
            [*scope, "table_id"], source_schema="data", referent_schema="data",
        )


def downgrade() -> None:
    raise RuntimeError("数据来源范围关联不允许自动降级")
