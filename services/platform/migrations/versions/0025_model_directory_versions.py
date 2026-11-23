import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0025_model_directory_versions"
down_revision = "0024_identity_credential_locks"
branch_labels = None
depends_on = None


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "directory_sequence",
        *scope_columns(),
        sa.Column("sequence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("environment_id", "organization_id"),
        sa.CheckConstraint("sequence>=0", name="directory_sequence_nonnegative"),
        schema="model_gateway",
    )
    op.create_table(
        "directory_version",
        *scope_columns(),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "model_id", "version"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "sequence", name="directory_version_sequence"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "model_id"],
            [
                "model_gateway.model_resource.environment_id",
                "model_gateway.model_resource.organization_id",
                "model_gateway.model_resource.model_id",
            ],
        ),
        sa.CheckConstraint("version>0 AND sequence>0", name="directory_version_numbers"),
        sa.CheckConstraint("source IN ('Recorded','Backfilled')", name="directory_version_source"),
        sa.CheckConstraint(
            "document->>'environment_id'=environment_id::text AND "
            "document->>'organization_id'=organization_id::text AND "
            "document->>'model_id'=model_id::text AND document->>'version'=version::text",
            name="directory_version_document_identity",
        ),
        schema="model_gateway",
    )
    op.create_index(
        "directory_version_watermark",
        "directory_version",
        ["environment_id", "organization_id", "sequence"],
        schema="model_gateway",
    )
    op.create_index(
        "directory_version_model",
        "directory_version",
        ["environment_id", "organization_id", "model_id", "version"],
        schema="model_gateway",
    )
    op.create_table(
        "directory_snapshot",
        *scope_columns(),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filters", JSONB(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "snapshot_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "as_of", name="directory_snapshot_as_of"
        ),
        sa.CheckConstraint("sequence>=0", name="directory_snapshot_sequence"),
        sa.CheckConstraint("length(purpose)>0", name="directory_snapshot_purpose"),
        sa.CheckConstraint("jsonb_typeof(filters)='object'", name="directory_snapshot_filters"),
        schema="model_gateway",
    )
    op.create_table(
        "export_job",
        *scope_columns(),
        sa.Column("export_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("scope_snapshot_ref", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("filters", JSONB(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("result_ref", sa.Text()),
        sa.Column("checksum", sa.CHAR(64)),
        sa.Column("error", JSONB()),
        sa.Column("models", JSONB(), nullable=False),
        sa.Column("content", JSONB()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "export_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "job_id", name="export_job_identity"
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "principal_id",
            "request_key",
            name="export_job_request",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "scope_snapshot_ref"],
            [
                "model_gateway.directory_snapshot.environment_id",
                "model_gateway.directory_snapshot.organization_id",
                "model_gateway.directory_snapshot.snapshot_id",
            ],
        ),
        sa.CheckConstraint(
            "state IN ('Pending','Ready','Failed','Unknown')", name="export_job_state"
        ),
        sa.CheckConstraint(
            "state<>'Ready' OR (result_ref IS NOT NULL AND checksum IS NOT NULL "
            "AND jsonb_typeof(content)='object' AND error IS NULL)",
            name="export_job_ready_fields",
        ),
        sa.CheckConstraint(
            "state<>'Failed' OR (error IS NOT NULL AND jsonb_typeof(error)='object')",
            name="export_job_failed_fields",
        ),
        sa.CheckConstraint("length(request_key)>0", name="export_job_request_key"),
        sa.CheckConstraint("jsonb_typeof(models)='array'", name="export_job_models"),
        schema="model_gateway",
    )
    for table in (
        "directory_sequence",
        "directory_version",
        "directory_snapshot",
        "export_job",
    ):
        op.execute(sa.text(f"ALTER TABLE model_gateway.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE model_gateway.{table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY model_gateway_scope ON model_gateway.{table} USING ("
                "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
                "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
                "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')"
                "::uuid AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')"
                "::uuid)"
            )
        )
    for table in ("directory_version", "directory_snapshot", "export_job"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON "
                f"model_gateway.{table} FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
            )
        )
    op.execute(
        sa.text(
            "WITH ordered AS (SELECT environment_id,organization_id,model_id,version,document,"
            "row_number() OVER (PARTITION BY environment_id,organization_id "
            "ORDER BY CAST(document->>'created_at' AS timestamptz),model_id) AS sequence "
            "FROM model_gateway.model_resource) "
            "INSERT INTO model_gateway.directory_version(environment_id,organization_id,model_id,"
            "version,sequence,document,source,created_at) SELECT environment_id,organization_id,"
            "model_id,version,sequence,document,'Backfilled',"
            "CAST(document->>'updated_at' AS timestamptz) FROM ordered"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_gateway.directory_sequence(environment_id,organization_id,sequence) "
            "SELECT environment_id,organization_id,max(sequence) FROM "
            "model_gateway.directory_version GROUP BY environment_id,organization_id"
        )
    )


def downgrade() -> None:
    raise RuntimeError("模型目录历史与导出记录不允许自动降级")
