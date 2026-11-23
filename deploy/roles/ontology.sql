CREATE ROLE senly_ontology LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA ontology TO senly_ontology;
GRANT SELECT, INSERT, UPDATE ON ontology.object_definition, ontology.rule_definition,
    ontology.object_relation, ontology.consumer TO senly_ontology;
GRANT SELECT, INSERT ON ontology.command TO senly_ontology;
GRANT USAGE ON SCHEMA tooling, data TO senly_ontology;
GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id, tool_version,
    status, mode) ON tooling.tool TO senly_ontology;
GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
    ON tooling.tool_version TO senly_ontology;
GRANT SELECT (environment_id, organization_id, resource_id, status, validation_state)
    ON data.source_connection TO senly_ontology;
GRANT USAGE ON SCHEMA governance TO senly_ontology;
GRANT SELECT, INSERT ON governance.audit_event TO senly_ontology;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_ontology;
GRANT SELECT, INSERT ON ontology.rule_validation_request TO senly_ontology;
GRANT USAGE ON SCHEMA runtime, assets, identity TO senly_ontology;
GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_ontology;
GRANT UPDATE (asset_id) ON assets.revision TO senly_ontology;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_ontology;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_ontology;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_ontology;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_ontology;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text), identity.lock_session(uuid, text),
    identity.lock_token_revocation(uuid, text, text) TO senly_ontology;
GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.step_attempt,
    runtime.wait, runtime.stream_head, runtime.resource_projection, runtime.result TO senly_ontology;
GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head,
    runtime.stream_cursor, runtime.stream_event, runtime.resource_projection,
    runtime.result, runtime.checkpoint, runtime.outbox TO senly_ontology;
GRANT UPDATE (status, version, finished_at) ON runtime.run TO senly_ontology;
GRANT UPDATE (status, version) ON runtime.step TO senly_ontology;
GRANT UPDATE (status, available_at) ON runtime.job TO senly_ontology;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_ontology;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_ontology;
GRANT SELECT ON ontology.rule_validation_result TO senly_ontology;
GRANT USAGE ON SCHEMA ontology, data, tooling TO senly_c03_runtime;
GRANT SELECT ON ontology.rule_validation_request TO senly_c03_runtime;
GRANT SELECT, INSERT ON ontology.rule_validation_result TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, rule_id, version, status, definition)
    ON ontology.rule_definition TO senly_c03_runtime;
GRANT UPDATE (status, validation_state, updated_at) ON ontology.rule_definition TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id, tool_version,
    status, mode) ON tooling.tool TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
    ON tooling.tool_version TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, resource_id, status, validation_state)
    ON data.source_connection TO senly_c03_runtime;
GRANT SELECT ON assets.validation TO senly_c03_runtime;
GRANT INSERT ON governance.audit_event TO senly_c03_runtime;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_c03_runtime;
