GRANT USAGE ON SCHEMA identity TO senly_fr31_content;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_fr31_content;
GRANT SELECT(environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_fr31_content;
GRANT SELECT(environment_id, issuer, token_digest) ON identity.revoked_token
    TO senly_fr31_content;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid,uuid) TO senly_fr31_content;
GRANT EXECUTE ON FUNCTION identity.lock_external_identity(uuid,text,text) TO senly_fr31_content;
GRANT EXECUTE ON FUNCTION identity.lock_session(uuid,text) TO senly_fr31_content;
GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid,text,text) TO senly_fr31_content;
