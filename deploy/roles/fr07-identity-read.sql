GRANT USAGE ON SCHEMA identity TO senly_fr07_gateway;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_fr07_gateway;
GRANT SELECT (environment_id,issuer,token_digest) ON identity.revoked_token TO senly_fr07_gateway;
GRANT SELECT (environment_id,session_digest,principal_id,authentication_version,expires_at,revoked_at)
    ON identity.session TO senly_fr07_gateway;
GRANT SELECT (environment_id,session_digest,principal_id,scope_id,scope_version,
    organization_id,membership_id,position_id,purpose,policy_version,selected_at,expires_at)
    ON identity.session_scope TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid,uuid) TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION identity.lock_external_identity(uuid,text,text) TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION identity.lock_session(uuid,text) TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid,text,text) TO senly_fr07_gateway;
