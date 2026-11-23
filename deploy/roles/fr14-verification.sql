GRANT USAGE ON SCHEMA identity TO senly_fr14_gateway, senly_fr14_worker;
GRANT SELECT ON identity.verification_job TO senly_fr14_gateway, senly_fr14_worker;
GRANT INSERT (environment_id, organization_id, grant_id, request_version, pending_version,
    run_id, step_id, job_id, principal_id, scope_id, scope_version, policy_version,
    scope_snapshot, context_snapshot, command, request_hash, client_key, state,
    output_type, output_version, created_at, updated_at)
    ON identity.verification_job TO senly_fr14_gateway;
GRANT UPDATE (state, result_ref, updated_at, finished_at, error)
    ON identity.verification_job TO senly_fr14_worker;
