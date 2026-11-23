from alembic import op

revision = "0057_opportunity_scope_refs"
down_revision = "0056_domain_scope_references"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "planning_scene_identity", "planning_scene", [*scope, "scene_id"], schema="opportunities"
    )
    op.create_unique_constraint(
        "service_request_identity", "service_request", [*scope, "request_id"],
        schema="opportunities",
    )
    for table in ("scene_evidence", "scene_score", "scene_review", "scene_roadmap", "scene_exit"):
        op.create_foreign_key(
            f"{table}_scene_scope_fk", table, "planning_scene", [*scope, "scene_id"],
            [*scope, "scene_id"], source_schema="opportunities", referent_schema="opportunities",
        )
    op.create_foreign_key(
        "service_request_revision_scope_fk", "service_request_revision", "service_request",
        [*scope, "request_id"], [*scope, "request_id"],
        source_schema="opportunities", referent_schema="opportunities",
    )


def downgrade() -> None:
    raise RuntimeError("机会领域范围关联不允许自动降级")
