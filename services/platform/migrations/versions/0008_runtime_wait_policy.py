import sqlalchemy as sa
from alembic import op

revision = "0008_runtime_wait_policy"
down_revision = "0007_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE runtime.run SET admission=jsonb_set(admission,'{nodes}', "
            "(SELECT jsonb_agg(CASE WHEN node ? 'complete_when_wait_resolved' THEN node "
            "ELSE node || jsonb_build_object('complete_when_wait_resolved',false) END "
            "ORDER BY ordinal) FROM jsonb_array_elements(admission->'nodes') "
            "WITH ORDINALITY AS items(node,ordinal))) "
            "WHERE admission IS NOT NULL AND jsonb_typeof(admission->'nodes')='array' "
            "AND jsonb_array_length(admission->'nodes')>0"
        )
    )


def downgrade() -> None:
    raise RuntimeError("等待节点策略不支持逆向迁移")
