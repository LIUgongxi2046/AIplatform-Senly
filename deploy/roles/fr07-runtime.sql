GRANT SELECT ON model_gateway.export_binding TO senly_fr07_gateway;
GRANT SELECT, INSERT ON model_gateway.verification_execution TO senly_fr07_gateway;
REVOKE UPDATE, DELETE ON model_gateway.verification_execution FROM senly_fr07_gateway;
GRANT SELECT, INSERT ON model_gateway.verification_authority TO senly_fr07_gateway;
REVOKE UPDATE, DELETE ON model_gateway.verification_authority FROM senly_fr07_gateway;
GRANT SELECT ON model_gateway.verification_execution TO senly_c03_runtime;
GRANT USAGE ON SCHEMA assets TO senly_fr07_gateway;
GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_fr07_gateway;
GRANT UPDATE (asset_revision_id) ON assets.revision TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION assets.read_published_skill_package(uuid, uuid, uuid, text)
    TO senly_fr07_gateway;
GRANT USAGE ON SCHEMA content TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION content.lock_run_original(uuid, uuid, uuid, uuid, uuid, text)
    TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION content.lock_skill_original(
    uuid, uuid, uuid, bigint, uuid, uuid, uuid, text, text, text, bigint
) TO senly_fr07_gateway;
GRANT SELECT ON content.source_policy, content.source_revision, content.source_current,
    content.source_license, content.retention_rule, content.source_acl TO senly_fr07_gateway;
GRANT UPDATE (policy_id) ON content.source_policy TO senly_fr07_gateway;
GRANT UPDATE (source_id) ON content.source_current, content.source_license, content.source_acl
    TO senly_fr07_gateway;
GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_fr07_gateway;
GRANT USAGE ON SCHEMA context TO senly_fr07_gateway;
GRANT SELECT ON context.data_processing_policy, context.data_processing_policy_current
    TO senly_fr07_gateway;
GRANT EXECUTE ON FUNCTION context.lock_data_processing_policy(uuid, uuid, boolean)
    TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, export_id, run_id, step_id, job_id)
    ON model_gateway.export_binding TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, initiator_id, executor_id, application_id,
    manifest_id, client_key, request_hash, status, deadline_at, session_id, parent_run_id, purpose,
    input, admission, business_state, resumed_from_run_id)
    ON runtime.run TO senly_fr07_gateway;
GRANT UPDATE (status, finished_at) ON runtime.run TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, step_id, node_key, activation_no, status)
    ON runtime.step TO senly_fr07_gateway;
GRANT SELECT (environment_id, organization_id, run_id, step_id, node_key, activation_no, status,
    result_ref, version)
    ON runtime.step TO senly_fr07_gateway;
GRANT UPDATE (status, result_ref, version)
    ON runtime.step TO senly_fr07_gateway;
GRANT INSERT (job_id, environment_id, organization_id, run_id, step_id, queue, available_at, status)
    ON runtime.job TO senly_fr07_gateway;
GRANT UPDATE (status, available_at, lease_owner, lease_until, fence)
    ON runtime.job TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, job_id, fence, lease_owner, status)
    ON runtime.step_attempt TO senly_fr07_gateway;
GRANT UPDATE (status, finished_at) ON runtime.step_attempt TO senly_fr07_gateway;
GRANT UPDATE (status, version, document, resolved_at) ON runtime.wait TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, sequence, cursor, expires_at)
    ON runtime.stream_head TO senly_fr07_gateway;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, cursor, sequence, expires_at)
    ON runtime.stream_cursor TO senly_fr07_gateway;
GRANT INSERT (event_id, environment_id, organization_id, run_id, sequence, cursor, event, expires_at)
    ON runtime.stream_event TO senly_fr07_gateway;
GRANT INSERT (event_id, environment_id, organization_id, aggregate_id, aggregate_version,
    event_type, schema_version, payload_ref)
    ON runtime.outbox TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, result_ref, resource_type, object_id,
    version, schema_id, schema_version, content)
    ON runtime.result TO senly_fr07_gateway;
GRANT SELECT (environment_id, organization_id, run_id, result_ref, resource_type, object_id,
    version, schema_id, schema_version, content)
    ON runtime.result TO senly_fr07_gateway;
GRANT UPDATE (status, version, finished_at) ON runtime.run TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, resource_type, object_id, version,
    result_ref, sequence)
    ON runtime.resource_projection TO senly_fr07_gateway;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_fr07_gateway;
GRANT SELECT (environment_id, organization_id, run_id, resource_type, object_id, version,
    result_ref, sequence)
    ON runtime.resource_projection TO senly_fr07_gateway;
GRANT INSERT (environment_id, organization_id, run_id, step_id, version, document)
    ON runtime.checkpoint TO senly_fr07_gateway;
GRANT SELECT (environment_id, organization_id, run_id, step_id, version, document)
    ON runtime.checkpoint TO senly_fr07_gateway;
