import sqlalchemy as sa
from alembic import op

revision = "0023_identity_external_lock"
down_revision = "0022_metering_guards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.lock_external_identity(p_environment uuid, p_issuer text, "
            "p_subject text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER "
            "SET search_path=pg_catalog AS $$ BEGIN IF p_environment IS NULL OR "
            "p_issuer IS NULL OR length(p_issuer)=0 OR p_subject IS NULL OR length(p_subject)=0 "
            "OR p_environment IS DISTINCT FROM "
            "NULLIF(current_setting('senly.environment_id',true),'')::uuid THEN "
            "RAISE EXCEPTION 'External identity lock scope denied'; END IF; "
            "PERFORM 1 FROM identity.external_identity WHERE environment_id=p_environment "
            "AND issuer=p_issuer AND external_subject=p_subject FOR SHARE; RETURN FOUND; END $$"
        )
    )
    op.execute(
        sa.text(
            "REVOKE ALL ON FUNCTION identity.lock_external_identity(uuid,text,text) FROM PUBLIC"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION identity.lock_external_identity(uuid,text,text)"))
