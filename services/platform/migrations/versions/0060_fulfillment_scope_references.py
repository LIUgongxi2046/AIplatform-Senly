from alembic import op

revision = "0060_fulfillment_scope_refs"
down_revision = "0059_pharmacy_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    for parent, identifier in (
        ("source_request", "request_id"), ("fulfillment_record", "fulfillment_id")
    ):
        op.create_unique_constraint(
            f"{parent}_scope_identity", parent, [*scope, identifier], schema="fulfillment"
        )
    for child, parent, identifier in (
        ("source_document", "source_request", "request_id"),
        ("execution_event", "source_request", "request_id"),
        ("receipt_evidence", "source_request", "request_id"),
        ("fulfillment_event", "fulfillment_record", "fulfillment_id"),
        ("difference_record", "fulfillment_record", "fulfillment_id"),
        ("completion_review", "fulfillment_record", "fulfillment_id"),
    ):
        op.create_foreign_key(
            f"{child}_scope_fk", child, parent, [*scope, identifier], [*scope, identifier],
            source_schema="fulfillment", referent_schema="fulfillment",
        )


def downgrade() -> None:
    raise RuntimeError("履约范围关联不允许自动降级")
