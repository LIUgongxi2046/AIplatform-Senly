GRANT USAGE ON SCHEMA model_gateway TO senly_c03_runtime;
GRANT SELECT ON model_gateway.directory_version, model_gateway.directory_snapshot,
    model_gateway.export_binding TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, export_id, run_id, job_id, scope_snapshot_ref,
    principal_id, purpose, filters, state, result_ref, checksum, error, models, content,
    request_hash, created_at)
    ON model_gateway.export_job TO senly_c03_runtime;
GRANT UPDATE (state, result_ref, checksum) ON model_gateway.export_job TO senly_c03_runtime;
GRANT USAGE ON SCHEMA identity TO senly_c03_runtime;
GRANT SELECT ON identity.principal, identity.membership, identity.external_identity,
    identity.resource_grant TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid) TO senly_c03_runtime;
GRANT SELECT (environment_id, issuer, token_digest)
    ON identity.revoked_token TO senly_c03_runtime;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_c03_runtime;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION identity.lock_external_identity(uuid, text, text) TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION identity.lock_session(uuid, text) TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid, text, text) TO senly_c03_runtime;
