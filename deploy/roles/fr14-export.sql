CREATE ROLE senly_identity_export LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT UPDATE (status, version, document, resolved_at) ON runtime.wait TO senly_identity_export;
GRANT USAGE ON SCHEMA governance TO senly_identity_export;
GRANT SELECT, INSERT ON governance.audit_event TO senly_identity_export;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_identity_export;
GRANT USAGE ON SCHEMA identity TO senly_identity_export;
GRANT SELECT, INSERT ON identity.directory_export TO senly_identity_export;
GRANT UPDATE (state, result_ref, checksum, error) ON identity.directory_export TO senly_identity_export;
GRANT SELECT ON identity.managed_resource, identity.managed_revision TO senly_identity_export;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_identity_export;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_identity_export;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_identity_export;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_identity_export;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid) TO senly_identity_export;
GRANT EXECUTE ON FUNCTION identity.lock_external_identity(uuid, text, text) TO senly_identity_export;
GRANT EXECUTE ON FUNCTION identity.lock_session(uuid, text) TO senly_identity_export;
GRANT EXECUTE ON FUNCTION identity.lock_directory_shared(uuid, uuid, text) TO senly_identity_export;
GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid, text, text) TO senly_identity_export;
GRANT USAGE ON SCHEMA runtime TO senly_identity_export;
GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.wait, runtime.step_attempt,
    runtime.stream_head, runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
    runtime.result, runtime.checkpoint TO senly_identity_export;
GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head, runtime.stream_cursor,
    runtime.stream_event, runtime.outbox, runtime.result, runtime.resource_projection,
    runtime.checkpoint TO senly_identity_export;
GRANT UPDATE (status, finished_at, version) ON runtime.run TO senly_identity_export;
GRANT UPDATE (status, result_ref, version) ON runtime.step TO senly_identity_export;
GRANT UPDATE (status, available_at, lease_owner, lease_until, fence) ON runtime.job
    TO senly_identity_export;
GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
    ON runtime.step_attempt TO senly_identity_export;
GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_identity_export;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_identity_export;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_identity_export;
