GRANT SELECT ON model_gateway.export_authority TO senly_fr07_gateway, senly_c03_runtime;
GRANT INSERT (environment_id, organization_id, export_id, run_id, step_id, job_id,
    principal_id, scope_version, policy_version, session_scope_id, purpose, schema_version,
    authenticated_identity, execution_context, session_scope, authority_hash)
    ON model_gateway.export_authority TO senly_fr07_gateway;
