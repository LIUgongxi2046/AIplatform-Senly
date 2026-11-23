from alembic import op

revision = "0095_knowledge_cleanup"
down_revision = "0094_fulfillment_event_recorded"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr08_knowledge')
            THEN
                GRANT DELETE ON knowledge.chunk, knowledge.favorite TO senly_fr08_knowledge;
            END IF;
        END
        $block$
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr08_knowledge')
            THEN
                REVOKE DELETE ON knowledge.chunk, knowledge.favorite FROM senly_fr08_knowledge;
            END IF;
        END
        $block$
        """
    )
