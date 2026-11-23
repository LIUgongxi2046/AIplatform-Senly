from alembic import op

revision = "0063_tooling_scope_refs"
down_revision = "0062_identity_directory_locks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    scope = ["environment_id", "organization_id"]
    op.create_unique_constraint(
        "api_registry_identity", "api_registry", [*scope, "api_id"], schema="tooling"
    )
    for child, parent, identifier in (
        ("tool_version", "tool", "tool_id"),
        ("call_record", "tool", "tool_id"),
        ("api_version", "api_registry", "api_id"),
        ("access_grant", "api_registry", "api_id"),
        ("mcp_capability", "mcp_service", "service_id"),
    ):
        op.create_foreign_key(
            f"{child}_scope_fk", child, parent, [*scope, identifier], [*scope, identifier],
            source_schema="tooling", referent_schema="tooling",
        )
    op.create_foreign_key(
        "verification_run_tool_version_scope_fk", "verification_run", "tool_version",
        [*scope, "tool_id", "tool_version"], [*scope, "tool_id", "tool_version"],
        source_schema="tooling", referent_schema="tooling",
    )


def downgrade() -> None:
    raise RuntimeError("工具目录范围关联不允许自动降级")
