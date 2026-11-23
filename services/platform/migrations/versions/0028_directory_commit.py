import sqlalchemy as sa
from alembic import op

revision = "0028_directory_commit"
down_revision = "0027_export_binding_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "directory_commit",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "sequence"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "committed_at",
            name="directory_commit_time",
        ),
        sa.CheckConstraint("sequence >= 0", name="directory_commit_sequence"),
        schema="model_gateway",
    )
    op.execute(
        "INSERT INTO model_gateway.directory_commit("
        "environment_id,organization_id,sequence,committed_at) "
        "SELECT environment_id,organization_id,sequence,now() "
        "FROM model_gateway.directory_sequence"
    )
    op.add_column(
        "directory_snapshot",
        sa.Column("models", sa.JSON(), nullable=True),
        schema="model_gateway",
    )
    op.execute("ALTER TABLE model_gateway.directory_commit ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE model_gateway.directory_commit FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY model_gateway_scope ON model_gateway.directory_commit "
        "USING (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid) "
        "WITH CHECK (environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid "
        "AND organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid)"
    )
    op.execute(
        "CREATE TRIGGER directory_commit_immutable "
        "BEFORE UPDATE OR DELETE ON model_gateway.directory_commit "
        "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
    )


def downgrade() -> None:
    raise RuntimeError("模型目录提交水位不允许自动降级")
