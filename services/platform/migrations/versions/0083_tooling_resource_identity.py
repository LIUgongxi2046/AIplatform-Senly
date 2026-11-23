import sqlalchemy as sa
from alembic import op

revision = "0083_tooling_resource_identity"
down_revision = "0082_notification_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION tooling.guard_resource_identity() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            IF (NEW.environment_id, NEW.organization_id, NEW.resource_id) IS DISTINCT FROM
               (OLD.environment_id, OLD.organization_id, OLD.resource_id) OR
               to_jsonb(NEW)->TG_ARGV[0] IS DISTINCT FROM to_jsonb(OLD)->TG_ARGV[0] THEN
                RAISE EXCEPTION '资源编号及原范围不能修改' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table, identifier in (("tool", "tool_id"), ("api_registry", "api_id")):
        op.add_column(
            table,
            sa.Column(
                "resource_id",
                sa.Uuid(),
                nullable=False,
                server_default=sa.text("gen_random_uuid()"),
            ),
            schema="tooling",
        )
        op.create_unique_constraint(
            f"{table}_resource_identity",
            table,
            ["environment_id", "organization_id", "resource_id"],
            schema="tooling",
        )
        op.execute(
            f"CREATE TRIGGER resource_identity_guard BEFORE UPDATE ON tooling.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION tooling.guard_resource_identity('{identifier}')"
        )


def downgrade() -> None:
    raise RuntimeError("资源编号关联不允许自动降级")
