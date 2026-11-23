CREATE ROLE senly_fr07_reconcile LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA identity TO senly_fr07_reconcile;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_fr07_reconcile;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token
    TO senly_fr07_reconcile;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text),
    identity.lock_token_revocation(uuid, text, text) TO senly_fr07_reconcile;
GRANT USAGE ON SCHEMA model_gateway TO senly_fr07_reconcile;
GRANT SELECT (environment_id, organization_id, run_id, verification_id, model_id)
    ON model_gateway.verification_authority TO senly_fr07_reconcile;
GRANT EXECUTE ON FUNCTION model_gateway.reconcile_cancelled_verification(uuid, uuid, uuid, uuid, uuid)
    TO senly_fr07_reconcile;
GRANT USAGE ON SCHEMA governance TO senly_fr07_reconcile;
GRANT SELECT, INSERT ON governance.audit_event TO senly_fr07_reconcile;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_fr07_reconcile;
