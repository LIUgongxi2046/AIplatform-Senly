import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015_identity_management"
down_revision = "0014_model_verification"
branch_labels = None
depends_on = None

TABLES = (
    "managed_resource",
    "managed_revision",
    "management_command",
    "employee_identity",
    "external_identity",
)
PAYLOAD_SCOPE = (
    "jsonb_typeof(payload)='object' AND "
    "payload ?& ARRAY['environment_id','organization_id','resource_id','version'] AND "
    "payload->>'environment_id'=environment_id::text AND "
    "payload->>'organization_id'=organization_id::text AND "
    "payload->>'resource_id'=resource_id::text AND "
    "jsonb_typeof(payload->'version')='string' AND payload->>'version'=version::text"
)


def upgrade() -> None:
    op.create_table(
        "managed_resource",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("resource_kind", sa.String(32), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "resource_id"),
        sa.UniqueConstraint(
            "environment_id", "resource_id", name="managed_resource_environment_id"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "created_by"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("version>0 AND updated_at>=created_at", name="managed_resource_version"),
        sa.CheckConstraint(
            "resource_kind IN ('organizations','identity-mappings','authorization-roles',"
            "'service-identities','workspaces','resource-authorizations','credential-references')",
            name="managed_resource_kind",
        ),
        sa.CheckConstraint(
            "(" + PAYLOAD_SCOPE + " AND "
            "payload ?& ARRAY['created_by','created_at','updated_at'] AND "
            "payload->>'created_by'=created_by::text AND "
            "(payload->>'created_at')::timestamptz=created_at AND "
            "(payload->>'updated_at')::timestamptz=updated_at) IS TRUE",
            name="managed_resource_payload",
        ),
        schema="identity",
    )
    op.create_index(
        "managed_resource_directory",
        "managed_resource",
        ["environment_id", "organization_id", "resource_kind", "updated_at", "resource_id"],
        schema="identity",
    )
    op.create_table(
        "managed_revision",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "resource_id", "version"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "resource_id"],
            [
                "identity.managed_resource.environment_id",
                "identity.managed_resource.organization_id",
                "identity.managed_resource.resource_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "actor_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("version>0", name="managed_revision_version"),
        sa.CheckConstraint("length(operation_id)>0", name="managed_revision_operation"),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="managed_revision_hash"),
        sa.CheckConstraint("(" + PAYLOAD_SCOPE + ") IS TRUE", name="managed_revision_payload"),
        schema="identity",
    )
    op.create_table(
        "management_command",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.Column("client_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "principal_id", "operation_id", "client_key"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "resource_id", "result_version"],
            [
                "identity.managed_revision.environment_id",
                "identity.managed_revision.organization_id",
                "identity.managed_revision.resource_id",
                "identity.managed_revision.version",
            ],
        ),
        sa.CheckConstraint("result_version>0", name="management_command_version"),
        sa.CheckConstraint(
            "length(operation_id)>0 AND length(client_key)>0", name="management_command_keys"
        ),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="management_command_hash"),
        schema="identity",
    )
    op.create_table(
        "employee_identity",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.String(256), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("environment_id", "source_system_id", "employee_id"),
        sa.UniqueConstraint(
            "environment_id",
            "source_system_id",
            "employee_id",
            "principal_id",
            name="employee_identity_principal",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("length(btrim(employee_id))>0", name="employee_identity_identifier"),
        schema="identity",
    )
    op.create_table(
        "external_identity",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("external_subject", sa.Text(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("identity_provider_id", sa.Uuid()),
        sa.Column("source_system_id", sa.Uuid()),
        sa.Column("employee_id", sa.String(256)),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("environment_id", "issuer", "external_subject"),
        sa.UniqueConstraint(
            "environment_id",
            "principal_id",
            "issuer",
            "external_subject",
            name="external_identity_session",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "principal_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "source_system_id", "employee_id", "principal_id"],
            [
                "identity.employee_identity.environment_id",
                "identity.employee_identity.source_system_id",
                "identity.employee_identity.employee_id",
                "identity.employee_identity.principal_id",
            ],
        ),
        sa.CheckConstraint(
            "length(issuer)>0 AND length(external_subject)>0", name="external_identity_key"
        ),
        sa.CheckConstraint("version>0", name="external_identity_version"),
        sa.CheckConstraint(
            "employee_id IS NULL OR (source_system_id IS NOT NULL "
            "AND length(btrim(employee_id))>0)",
            name="external_identity_employee_source",
        ),
        schema="identity",
    )
    op.execute(
        sa.text(
            "INSERT INTO identity.external_identity(environment_id,issuer,external_subject,"
            "principal_id,enabled) SELECT environment_id,issuer,subject,principal_id,enabled "
            "FROM identity.principal"
        )
    )
    op.drop_constraint(
        "session_environment_id_principal_id_issuer_subject_fkey",
        "session",
        schema="identity",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "session_external_identity",
        "session",
        "external_identity",
        ["environment_id", "principal_id", "issuer", "subject"],
        ["environment_id", "principal_id", "issuer", "external_subject"],
        source_schema="identity",
        referent_schema="identity",
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.register_canonical_external_identity() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ DECLARE linked uuid; BEGIN "
            "SELECT principal_id INTO linked FROM identity.external_identity WHERE "
            "environment_id=NEW.environment_id AND issuer=NEW.issuer "
            "AND external_subject=NEW.subject; IF FOUND THEN "
            "IF linked<>NEW.principal_id THEN RAISE EXCEPTION '外部身份已经关联其他主体'; "
            "END IF; ELSE INSERT INTO identity.external_identity(environment_id,issuer,"
            "external_subject,principal_id,enabled) VALUES(NEW.environment_id,NEW.issuer,"
            "NEW.subject,NEW.principal_id,NEW.enabled); END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER principal_external_identity AFTER INSERT OR UPDATE OF issuer,subject "
            "ON identity.principal FOR EACH ROW "
            "EXECUTE FUNCTION identity.register_canonical_external_identity()"
        )
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.reject_management_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '身份管理记录只允许追加'; END $$"
        )
    )
    for name in ("managed_revision", "management_command", "employee_identity"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON identity.{name} "
                "FOR EACH ROW EXECUTE FUNCTION identity.reject_management_mutation()"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.protect_managed_resource() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF (NEW.environment_id,NEW.organization_id,NEW.resource_id,"
            "NEW.resource_kind,NEW.created_by,NEW.created_at) IS DISTINCT FROM "
            "(OLD.environment_id,OLD.organization_id,OLD.resource_id,OLD.resource_kind,"
            "OLD.created_by,OLD.created_at) OR NEW.version<>OLD.version+1 THEN "
            "RAISE EXCEPTION '身份管理资源身份或版本无效'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER managed_resource_identity BEFORE UPDATE ON identity.managed_resource "
            "FOR EACH ROW EXECUTE FUNCTION identity.protect_managed_resource()"
        )
    )
    scope = "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid"
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE identity.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE identity.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY identity_scope ON identity.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER principal_external_identity ON identity.principal"))
    op.execute(sa.text("DROP FUNCTION identity.register_canonical_external_identity()"))
    op.drop_constraint(
        "session_external_identity", "session", schema="identity", type_="foreignkey"
    )
    op.create_foreign_key(
        "session_environment_id_principal_id_issuer_subject_fkey",
        "session",
        "principal",
        ["environment_id", "principal_id", "issuer", "subject"],
        ["environment_id", "principal_id", "issuer", "subject"],
        source_schema="identity",
        referent_schema="identity",
    )
    for name in reversed(TABLES):
        op.drop_table(name, schema="identity")
    op.execute(sa.text("DROP FUNCTION identity.protect_managed_resource()"))
    op.execute(sa.text("DROP FUNCTION identity.reject_management_mutation()"))
