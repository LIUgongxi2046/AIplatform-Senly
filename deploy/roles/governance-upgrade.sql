DO $roles$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'senly_harness') THEN
        CREATE ROLE senly_harness LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'senly_plugins') THEN
        CREATE ROLE senly_plugins LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
    IF EXISTS (
        SELECT FROM pg_catalog.pg_roles
        WHERE rolname IN ('senly_harness', 'senly_ontology', 'senly_plugins', 'senly_c03_runtime')
          AND (rolsuper OR rolbypassrls)
    ) THEN
        RAISE EXCEPTION '治理服务数据库角色必须受行级安全策略限制';
    END IF;
END
$roles$;

GRANT USAGE ON SCHEMA harness TO senly_harness, senly_c03_runtime;
GRANT SELECT, INSERT, UPDATE ON harness.sandbox_profile, harness.profile_revision,
    harness.hook_policy, harness.sandbox_execution_record, harness.online_eval_rule,
    harness.golden_sample_candidate TO senly_harness;
GRANT SELECT, INSERT ON harness.hook_decision_record, harness.trajectory_snapshot TO senly_harness;
GRANT SELECT ON harness.sandbox_profile, harness.profile_revision, harness.hook_policy
    TO senly_c03_runtime;

GRANT USAGE ON SCHEMA ontology TO senly_ontology;
GRANT SELECT ON ontology.v_legacy_0142_object_readonly TO senly_ontology;
GRANT SELECT, INSERT, UPDATE ON ontology.strong_object_type, ontology.strong_link_type,
    ontology.semantic_interface, ontology.action_type_definition, ontology.security_marking,
    ontology.lineage_edge, ontology.action_proposal TO senly_ontology;
GRANT DELETE ON ontology.semantic_interface TO senly_ontology;
GRANT USAGE ON SCHEMA ontology TO senly_c03_runtime;
GRANT SELECT ON ontology.lineage_edge TO senly_c03_runtime;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'senly_data') THEN
        GRANT USAGE ON SCHEMA ontology TO senly_data;
        GRANT SELECT ON ontology.lineage_edge TO senly_data;
        GRANT UPDATE (revalidation_state) ON ontology.lineage_edge TO senly_data;
    END IF;
    IF to_regclass('ontology.ontology_pack_import') IS NOT NULL THEN
        GRANT SELECT, INSERT ON ontology.ontology_pack_import TO senly_ontology;
    END IF;
    IF to_regclass('ontology.source_object') IS NOT NULL THEN
        GRANT SELECT, INSERT ON ontology.source_object, ontology.source_link TO senly_ontology;
        GRANT UPDATE (valid_until) ON ontology.source_object TO senly_ontology;
        GRANT SELECT ON ontology.source_object, ontology.source_link, ontology.security_marking,
            ontology.strong_object_type, ontology.strong_link_type TO senly_c03_runtime;
        GRANT UPDATE (valid_until) ON ontology.source_object TO senly_c03_runtime;
        GRANT SELECT, INSERT, UPDATE ON ontology.action_proposal TO senly_c03_runtime;
        GRANT USAGE ON SCHEMA integration TO senly_c03_runtime;
        GRANT SELECT, INSERT ON integration.action_intent, integration.action_receipt TO senly_c03_runtime;
        GRANT UPDATE (status, version) ON integration.action_intent TO senly_c03_runtime;
        GRANT SELECT ON ontology.action_type_definition, ontology.rule_definition TO senly_c03_runtime;
        GRANT USAGE ON SCHEMA tooling, data TO senly_c03_runtime;
        GRANT SELECT (environment_id, organization_id, resource_id, revision, tool_id, tool_version,
            status, mode) ON tooling.tool TO senly_c03_runtime;
        GRANT SELECT (environment_id, organization_id, tool_id, tool_version, status)
            ON tooling.tool_version TO senly_c03_runtime;
    END IF;
END $$;

GRANT USAGE ON SCHEMA plugins TO senly_plugins, senly_c03_runtime;
GRANT SELECT, INSERT, UPDATE ON plugins.plugin_package, plugins.plugin_scan_issue,
    plugins.plugin_installation, plugins.mcp_drift_record TO senly_plugins;
GRANT SELECT, INSERT ON plugins.emergency_disable_receipt TO senly_plugins;
GRANT SELECT (environment_id, organization_id, binding_id, plugin_id, token_endpoint,
    delegated_scopes, client_id, secret_mask, kms_key_ref, version, updated_at),
    INSERT, UPDATE ON plugins.credential_broker_binding TO senly_plugins;
GRANT SELECT ON plugins.plugin_installation TO senly_c03_runtime;

GRANT USAGE ON SCHEMA runtime, governance TO senly_harness, senly_plugins;
GRANT INSERT ON runtime.outbox TO senly_harness, senly_plugins;
GRANT SELECT, INSERT ON governance.audit_event TO senly_harness, senly_plugins;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_harness, senly_plugins;
GRANT USAGE ON SCHEMA assets, tooling TO senly_plugins;
GRANT SELECT ON assets.revision TO senly_plugins;
GRANT SELECT (environment_id, organization_id, service_id, name, revision, status, endpoint)
    ON tooling.mcp_service TO senly_plugins;
GRANT UPDATE (status, revision, updated_at) ON tooling.mcp_service TO senly_plugins;

DO $wiring$
BEGIN
    IF to_regclass('harness.harness_profile_binding') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE ON harness.harness_profile_binding TO senly_harness;
        GRANT SELECT, UPDATE ON harness.online_eval_task TO senly_harness;
        GRANT USAGE ON SCHEMA quality TO senly_harness;
        GRANT SELECT (environment_id, organization_id, evaluation_id, snapshot, dependency_snapshot)
            ON quality.evaluation TO senly_harness;
        GRANT SELECT (environment_id, organization_id, evaluation_id, report)
            ON quality.evaluation_result TO senly_harness;
        GRANT USAGE ON SCHEMA catalog, assets TO senly_harness;
        GRANT SELECT (environment_id, organization_id, application_id, project_id, version)
            ON catalog.application TO senly_harness;
        GRANT SELECT (environment_id, organization_id, application_id, revision, name)
            ON catalog.application_revision TO senly_harness;
        GRANT SELECT (environment_id, organization_id, asset_id, asset_revision_id,
            project_id, kind, status) ON assets.revision TO senly_harness;
        GRANT USAGE ON SCHEMA quality TO senly_ontology;
        GRANT SELECT (environment_id, organization_id, evaluation_id, dependency_snapshot)
            ON quality.evaluation TO senly_ontology;
        GRANT SELECT (environment_id, organization_id, evaluation_id, report)
            ON quality.evaluation_result TO senly_ontology;
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'senly_data') THEN
            GRANT UPDATE (blocked_at, revalidation_evaluation_id) ON ontology.lineage_edge
                TO senly_data;
        END IF;
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'senly_tooling') THEN
            GRANT USAGE ON SCHEMA plugins TO senly_tooling;
            GRANT SELECT (environment_id, organization_id, binding_id, plugin_id,
                token_endpoint, delegated_scopes, client_id, secret_mask, kms_key_ref,
                version, updated_at, client_secret_cipher)
                ON plugins.credential_broker_binding TO senly_tooling;
        END IF;
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'senly_fr31_assets') THEN
            GRANT USAGE ON SCHEMA harness TO senly_fr31_assets;
            GRANT SELECT ON harness.golden_sample_candidate TO senly_fr31_assets;
            GRANT UPDATE (status, expected_behavior, version, reviewer_id, target_draft_revision)
                ON harness.golden_sample_candidate TO senly_fr31_assets;
        END IF;
        GRANT SELECT ON harness.harness_profile_binding TO senly_c03_runtime;
        GRANT SELECT (environment_id, organization_id, rule_id, application_id, enabled,
            version, target_dataset_id) ON harness.online_eval_rule TO senly_c03_runtime;
        GRANT SELECT, INSERT ON harness.online_eval_task, harness.hook_decision_record,
            harness.trajectory_snapshot TO senly_c03_runtime;
        GRANT SELECT ON governance.audit_event TO senly_c03_runtime;
        GRANT USAGE ON SCHEMA metering TO senly_c03_runtime;
        GRANT SELECT (environment_id, organization_id, run_id, native_unit, input_units,
            output_units) ON metering.model_call TO senly_c03_runtime;
        GRANT SELECT (environment_id, organization_id, event_id, event_type, payload_ref,
            created_at, delivered_at), UPDATE (delivered_at) ON runtime.outbox TO senly_harness;
        DROP POLICY IF EXISTS harness_outbox_read ON runtime.outbox;
        CREATE POLICY harness_outbox_read ON runtime.outbox AS RESTRICTIVE
            FOR SELECT TO senly_harness USING (event_type = 'harness.eval.requested');
        DROP POLICY IF EXISTS harness_outbox_update ON runtime.outbox;
        CREATE POLICY harness_outbox_update ON runtime.outbox AS RESTRICTIVE
            FOR UPDATE TO senly_harness USING (event_type = 'harness.eval.requested');
        DROP POLICY IF EXISTS plugins_outbox_insert ON runtime.outbox;
        CREATE POLICY plugins_outbox_insert ON runtime.outbox AS RESTRICTIVE
            FOR INSERT TO senly_plugins WITH CHECK (
                event_type IN ('plugin.emergency_disabled', 'plugin.mcp.drift_detected')
            );
        GRANT SELECT, INSERT, UPDATE ON plugins.mcp_reviewed_baseline TO senly_plugins;
    END IF;
END
$wiring$;
