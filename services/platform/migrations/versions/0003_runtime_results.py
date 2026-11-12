import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import SchemaItem

revision = "0003_runtime_results"
down_revision = "0002_runtime_scope"
branch_labels = None
depends_on = None

TABLES = ("result", "stream_head", "stream_event", "resource_projection", "consumer_projection")
SCOPE = (
    "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid "
    "AND organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
)


def upgrade() -> None:
    op.create_table(
        "result",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("result_ref", sa.Uuid(), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("schema_id", sa.Text(), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "result_ref"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "resource_type",
            "object_id",
            "version",
            name="result_resource_version",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "resource_type",
            "object_id",
            "version",
            "result_ref",
            name="result_resource_identity",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("version > 0", name="result_positive_version"),
        sa.CheckConstraint(
            r"schema_version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'", name="result_schema_version"
        ),
        sa.CheckConstraint(
            "resource_type IN ('step','message','message_content','reference',"
            "'action','usage','audit')",
            name="result_resource_type",
        ),
        schema="runtime",
    )
    op.create_table(
        "stream_head",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cursor", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "run_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("sequence >= 0", name="stream_head_sequence"),
        schema="runtime",
    )
    op.create_table(
        "stream_event",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("cursor", sa.Uuid(), nullable=False),
        sa.Column("event", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", "sequence", name="stream_event_sequence"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "run_id", "cursor", name="stream_event_cursor"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint("sequence > 0", name="stream_event_positive_sequence"),
        sa.CheckConstraint("jsonb_typeof(event) = 'object'", name="stream_event_object"),
        schema="runtime",
    )
    op.create_index("stream_event_expiry", "stream_event", ["expires_at"], schema="runtime")
    for name in ("resource_projection", "consumer_projection"):
        columns = [
            sa.Column("environment_id", sa.Uuid(), nullable=False),
            sa.Column("organization_id", sa.Uuid(), nullable=False),
            sa.Column("run_id", sa.Uuid(), nullable=False),
            sa.Column("resource_type", sa.String(32), nullable=False),
            sa.Column("object_id", sa.Uuid(), nullable=False),
            sa.Column("version", sa.BigInteger(), nullable=False),
            sa.Column("result_ref", sa.Uuid(), nullable=False),
        ]
        primary_key = ["environment_id", "organization_id", "run_id", "resource_type", "object_id"]
        constraints: list[SchemaItem] = [
            sa.ForeignKeyConstraint(
                ["environment_id", "organization_id", "run_id"],
                ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
            ),
            sa.ForeignKeyConstraint(
                [
                    "environment_id",
                    "organization_id",
                    "run_id",
                    "resource_type",
                    "object_id",
                    "version",
                    "result_ref",
                ],
                [
                    "runtime.result.environment_id",
                    "runtime.result.organization_id",
                    "runtime.result.run_id",
                    "runtime.result.resource_type",
                    "runtime.result.object_id",
                    "runtime.result.version",
                    "runtime.result.result_ref",
                ],
                name=name + "_result_identity",
            ),
            sa.CheckConstraint("version > 0", name=name + "_positive_version"),
        ]
        if name == "resource_projection":
            columns.append(sa.Column("sequence", sa.BigInteger(), nullable=False))
            constraints.append(
                sa.CheckConstraint("sequence > 0", name="resource_projection_sequence")
            )
        else:
            columns.append(sa.Column("consumer", sa.String(100), nullable=False))
            primary_key.insert(2, "consumer")
        op.create_table(
            name, *columns, sa.PrimaryKeyConstraint(*primary_key), *constraints, schema="runtime"
        )
    op.add_column("outbox", sa.Column("delivery_owner", sa.Uuid()), schema="runtime")
    op.add_column(
        "outbox", sa.Column("delivery_until", sa.DateTime(timezone=True)), schema="runtime"
    )
    op.add_column(
        "outbox",
        sa.Column("delivery_fence", sa.BigInteger(), nullable=False, server_default="0"),
        schema="runtime",
    )
    op.create_check_constraint(
        "outbox_delivery_lease",
        "outbox",
        "(delivery_owner IS NULL) = (delivery_until IS NULL)",
        schema="runtime",
    )
    op.create_check_constraint(
        "outbox_delivery_fence", "outbox", "delivery_fence >= 0", schema="runtime"
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION runtime.prevent_immutable_change() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION '不可变记录不允许修改' USING ERRCODE = '55000'; END; $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER result_immutable BEFORE UPDATE OR DELETE ON runtime.result "
            "FOR EACH ROW EXECUTE FUNCTION runtime.prevent_immutable_change()"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER stream_event_immutable BEFORE UPDATE ON runtime.stream_event "
            "FOR EACH ROW EXECUTE FUNCTION runtime.prevent_immutable_change()"
        )
    )
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE runtime.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE runtime.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY runtime_scope ON runtime.{name} "
                f"USING ({SCOPE}) WITH CHECK ({SCOPE})"
            )
        )


def downgrade() -> None:
    op.drop_constraint("outbox_delivery_fence", "outbox", schema="runtime", type_="check")
    op.drop_constraint("outbox_delivery_lease", "outbox", schema="runtime", type_="check")
    for name in ("delivery_fence", "delivery_until", "delivery_owner"):
        op.drop_column("outbox", name, schema="runtime")
    for name in reversed(TABLES):
        op.drop_table(name, schema="runtime")
    op.execute(sa.text("DROP FUNCTION runtime.prevent_immutable_change()"))
