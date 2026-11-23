CREATE ROLE senly_personal_notification LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA personal TO senly_personal_notification;
GRANT SELECT ON personal.notification_policy TO senly_personal_notification;
GRANT EXECUTE ON FUNCTION personal.lock_notification_policy_shared(uuid, uuid, uuid) TO senly_personal_notification;
GRANT SELECT, INSERT, UPDATE ON personal.notification_settings, personal.notification_message, personal.notification_delivery_attempt TO senly_personal_notification;
GRANT SELECT, INSERT ON personal.notification_settings_revision, personal.notification_delivery_receipt, personal.notification_read_receipt, personal.notification_command TO senly_personal_notification;
GRANT SELECT, INSERT ON personal.notification_consumption TO senly_personal_notification;
GRANT SELECT, INSERT ON personal.notification_delivery_confirmation TO senly_personal_notification;
GRANT SELECT, INSERT ON personal.notification_outbox TO senly_personal_notification;
DO $$ BEGIN
    IF to_regclass('personal.notification_export') IS NOT NULL THEN
        GRANT SELECT, INSERT ON personal.notification_export, personal.notification_export_item
            TO senly_personal_notification;
        GRANT UPDATE (sealed, state, result_ref, checksum, error)
            ON personal.notification_export TO senly_personal_notification;
    END IF;
END $$;
GRANT UPDATE (state, error, updated_at) ON personal.notification_consumption TO senly_personal_notification;
GRANT USAGE ON SCHEMA identity TO senly_personal_notification;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership, identity.resource_grant TO senly_personal_notification;
GRANT SELECT (environment_id, session_digest, principal_id, issuer, subject, client_id,
    created_at, authentication_version, scope_version, expires_at, revoked_at)
    ON identity.session TO senly_personal_notification;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_personal_notification;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version, organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at) ON identity.session_scope TO senly_personal_notification;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid) TO senly_personal_notification;
GRANT EXECUTE ON FUNCTION identity.lock_external_identity(uuid, text, text) TO senly_personal_notification;
GRANT EXECUTE ON FUNCTION identity.lock_session(uuid, text) TO senly_personal_notification;
GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid, text, text) TO senly_personal_notification;
GRANT USAGE ON SCHEMA governance TO senly_personal_notification;
GRANT SELECT, INSERT ON governance.audit_event TO senly_personal_notification;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_personal_notification;
GRANT USAGE ON SCHEMA runtime TO senly_personal_notification;
GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.wait, runtime.step_attempt,
    runtime.stream_head, runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
    runtime.result, runtime.checkpoint, runtime.outbox TO senly_personal_notification;
GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head, runtime.stream_cursor,
    runtime.stream_event, runtime.outbox, runtime.result, runtime.resource_projection,
    runtime.checkpoint TO senly_personal_notification;
GRANT UPDATE (status, finished_at, version) ON runtime.run TO senly_personal_notification;
GRANT UPDATE (status, result_ref, version) ON runtime.step TO senly_personal_notification;
GRANT UPDATE (status, available_at, lease_owner, lease_until, fence) ON runtime.job TO senly_personal_notification;
GRANT UPDATE (status, version, document, resolved_at) ON runtime.wait TO senly_personal_notification;
GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
    ON runtime.step_attempt TO senly_personal_notification;
GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_personal_notification;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_personal_notification;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_personal_notification;
GRANT USAGE ON SCHEMA cases TO senly_personal_notification;
GRANT SELECT ON cases.business_event, cases.notification_outbox, cases.handoff, cases.business_case TO senly_personal_notification;
