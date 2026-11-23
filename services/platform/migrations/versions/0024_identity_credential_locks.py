import sqlalchemy as sa
from alembic import op

revision = "0024_identity_credential_locks"
down_revision = "0023_identity_external_lock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.lock_session(p_environment uuid, p_digest text) "
            "RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$ "
            "BEGIN IF p_environment IS NULL OR p_digest IS NULL OR p_digest !~ '^[a-f0-9]{64}$' "
            "OR p_environment IS DISTINCT FROM "
            "NULLIF(current_setting('senly.environment_id',true),'')::uuid THEN "
            "RAISE EXCEPTION 'Session lock scope denied'; END IF; "
            "PERFORM 1 FROM identity.session WHERE environment_id=p_environment "
            "AND session_digest=p_digest FOR SHARE; RETURN FOUND; END $$"
        )
    )
    op.execute(sa.text("REVOKE ALL ON FUNCTION identity.lock_session(uuid,text) FROM PUBLIC"))
    op.execute(
        sa.text(
            "CREATE FUNCTION identity.lock_token_revocation(p_environment uuid, p_issuer text, "
            "p_digest text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER "
            "SET search_path=pg_catalog AS $$ BEGIN IF p_environment IS NULL OR "
            "p_issuer IS NULL OR length(p_issuer)=0 OR p_digest IS NULL OR "
            "p_digest !~ '^[a-f0-9]{64}$' OR p_environment IS DISTINCT FROM "
            "NULLIF(current_setting('senly.environment_id',true),'')::uuid THEN "
            "RAISE EXCEPTION 'Token lock scope denied'; END IF; "
            "PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array("
            "'senly-token-revocation-v1',p_environment,p_issuer,p_digest)::text,0)); END $$"
        )
    )
    op.execute(
        sa.text("REVOKE ALL ON FUNCTION identity.lock_token_revocation(uuid,text,text) FROM PUBLIC")
    )


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION identity.lock_token_revocation(uuid,text,text)"))
    op.execute(sa.text("DROP FUNCTION identity.lock_session(uuid,text)"))
