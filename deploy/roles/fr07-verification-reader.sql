GRANT SELECT (environment_id, organization_id, verification_id, run_id, step_id, job_id,
    principal_id, model_id, revision, profile_ref, input_ref, scope_ref, budget_scope_id, purpose)
    ON model_gateway.verification_authority TO senly_c03_runtime;
GRANT SELECT (environment_id, organization_id, verification_id, run_id, model_id, revision, document)
    ON model_gateway.verification TO senly_c03_runtime;
GRANT USAGE ON SCHEMA assets, content TO senly_c03_runtime;
GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_c03_runtime;
GRANT UPDATE (asset_revision_id) ON assets.revision TO senly_c03_runtime;
GRANT SELECT ON content.source_policy, content.source_revision, content.source_current,
    content.source_license, content.retention_rule, content.source_acl TO senly_c03_runtime;
GRANT UPDATE (policy_id) ON content.source_policy TO senly_c03_runtime;
GRANT UPDATE (source_id) ON content.source_current, content.source_license, content.source_acl
    TO senly_c03_runtime;
GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_c03_runtime;
