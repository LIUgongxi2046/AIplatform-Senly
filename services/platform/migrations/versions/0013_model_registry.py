from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013_model_registry"
down_revision = "0012_model_call_identity"
branch_labels = None
depends_on = None

TABLES = (
    "model_resource",
    "model_revision",
    "verification",
    "activation",
    "run_binding",
    "exit_run",
    "command",
    "response",
)


def scope_columns() -> list[sa.Column[UUID]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("model_gateway"))
    op.create_table(
        "model_resource",
        *scope_columns(),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "model_id"),
        sa.CheckConstraint("version>0 AND revision>0", name="model_resource_versions"),
        sa.CheckConstraint(
            "status IN ('Draft','Verified','Enabled','Retiring','Disabled')",
            name="model_resource_status",
        ),
        sa.CheckConstraint(
            "document->>'environment_id'=environment_id::text AND "
            "document->>'organization_id'=organization_id::text AND "
            "document->>'model_id'=model_id::text AND "
            "document->>'version'=version::text AND document->>'revision'=revision::text AND "
            "document->>'status'=status",
            name="model_resource_document_identity",
        ),
        schema="model_gateway",
    )
    op.create_table(
        "model_revision",
        *scope_columns(),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("configuration_ref", sa.Uuid(), nullable=False),
        sa.Column("definition", JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "model_id", "revision"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "configuration_ref",
            name="model_revision_configuration",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id"],
            [
                "model_gateway.model_resource.environment_id",
                "model_gateway.model_resource.organization_id",
                "model_gateway.model_resource.model_id",
            ],
        ),
        sa.CheckConstraint("revision>0", name="model_revision_positive"),
        schema="model_gateway",
    )
    op.create_table(
        "verification",
        *scope_columns(),
        sa.Column("verification_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "verification_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "model_id",
            "revision",
            "verification_id",
            name="model_verification_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision"],
            [
                "model_gateway.model_revision.environment_id",
                "model_gateway.model_revision.organization_id",
                "model_gateway.model_revision.model_id",
                "model_gateway.model_revision.revision",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        schema="model_gateway",
    )
    op.create_table(
        "activation",
        *scope_columns(),
        sa.Column("activation_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("verification_id", sa.Uuid(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "activation_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "model_id",
            "revision",
            "activation_id",
            name="model_activation_revision",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision", "verification_id"],
            [
                "model_gateway.verification.environment_id",
                "model_gateway.verification.organization_id",
                "model_gateway.verification.model_id",
                "model_gateway.verification.revision",
                "model_gateway.verification.verification_id",
            ],
        ),
        schema="model_gateway",
    )
    op.create_table(
        "run_binding",
        *scope_columns(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("node_key", sa.String(128), nullable=False),
        sa.Column("capability", sa.String(64), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("activation_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "run_id", "node_key", "capability"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id", "revision", "activation_id"],
            [
                "model_gateway.activation.environment_id",
                "model_gateway.activation.organization_id",
                "model_gateway.activation.model_id",
                "model_gateway.activation.revision",
                "model_gateway.activation.activation_id",
            ],
        ),
        schema="model_gateway",
    )
    op.create_table(
        "exit_run",
        *scope_columns(),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("decision_ref", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "model_id", "decision_ref", "run_id"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id"],
            [
                "model_gateway.model_resource.environment_id",
                "model_gateway.model_resource.organization_id",
                "model_gateway.model_resource.model_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        schema="model_gateway",
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation", "client_key"
        ),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="model_command_digest"),
        sa.CheckConstraint("length(client_key)>0", name="model_command_key"),
        schema="model_gateway",
    )
    op.create_table(
        "response",
        *scope_columns(),
        sa.Column("response_ref", sa.Uuid(), nullable=False),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.String(256), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "response_ref"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "call_id",
            "source_key",
            name="model_response_source",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "call_id"],
            [
                "metering.model_call.environment_id",
                "metering.model_call.organization_id",
                "metering.model_call.call_id",
            ],
        ),
        schema="model_gateway",
    )
    scope = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE model_gateway.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE model_gateway.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY model_gateway_scope ON model_gateway.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )
    for name in ("model_revision", "activation", "run_binding", "exit_run", "command", "response"):
        op.execute(
            sa.text(
                "CREATE TRIGGER immutable_evidence BEFORE UPDATE OR DELETE "
                f"ON model_gateway.{name} "
                "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
            )
        )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="model_gateway")
    op.execute(sa.schema.DropSchema("model_gateway"))
