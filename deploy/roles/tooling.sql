CREATE ROLE senly_tooling LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA tooling TO senly_tooling;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA tooling TO senly_tooling;
REVOKE UPDATE, DELETE ON tooling.access_grant_revision, tooling.access_grant_command,
    tooling.access_grant_consumer_receipt, tooling.access_grant_verification_request,
    tooling.access_grant_verification, tooling.access_grant_event, tooling.access_grant_decision
    FROM senly_tooling;
REVOKE DELETE ON tooling.access_grant_record FROM senly_tooling;
GRANT DELETE ON tooling.mcp_capability TO senly_tooling;
GRANT USAGE ON SCHEMA runtime TO senly_tooling;
GRANT SELECT, INSERT ON runtime.outbox TO senly_tooling;
GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.step_attempt, runtime.wait,
    runtime.stream_head, runtime.resource_projection, runtime.result TO senly_tooling;
GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head,
    runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
    runtime.result, runtime.checkpoint TO senly_tooling;
GRANT UPDATE (status, version, finished_at) ON runtime.run TO senly_tooling;
GRANT UPDATE (status, version) ON runtime.step TO senly_tooling;
GRANT UPDATE (status, available_at) ON runtime.job TO senly_tooling;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_tooling;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_tooling;
GRANT UPDATE (result_ref) ON runtime.step TO senly_tooling;
GRANT UPDATE (lease_owner, lease_until, fence) ON runtime.job TO senly_tooling;
GRANT UPDATE (status) ON runtime.wait TO senly_tooling;
GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
    ON runtime.step_attempt TO senly_tooling;
GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_tooling;
GRANT USAGE ON SCHEMA identity TO senly_tooling;
GRANT USAGE ON SCHEMA assets TO senly_tooling;
GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_tooling;
GRANT UPDATE (asset_revision_id) ON assets.revision TO senly_tooling;
GRANT USAGE ON SCHEMA metering TO senly_tooling;
GRANT SELECT ON metering.budget_scope TO senly_tooling;
GRANT UPDATE (scope_id) ON metering.budget_scope TO senly_tooling;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_tooling;
GRANT SELECT (environment_id, organization_id, resource_kind, resource_id, payload)
    ON identity.managed_resource TO senly_tooling;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_tooling;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_tooling;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_tooling;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text),
    identity.lock_token_revocation(uuid, text, text), identity.lock_session(uuid, text),
    identity.lock_directory_shared(uuid, uuid, text) TO senly_tooling;
GRANT USAGE ON SCHEMA governance TO senly_tooling;
GRANT SELECT, INSERT ON governance.audit_event TO senly_tooling;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_tooling;
