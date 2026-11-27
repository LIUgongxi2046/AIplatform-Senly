CREATE ROLE senly_data LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA data TO senly_data;
GRANT SELECT, INSERT, UPDATE ON data.source_connection, data.source_quality_rule,
    data.sync_batch, data.sync_evidence, data.sync_rejection, data.sync_checkpoint,
    data.data_consumer, data.structure_change, data.data_table, data.data_record,
    data.data_table_candidate, data.data_relation, data.recovery_record, data.command,
    data.product_revision
    TO senly_data;
GRANT USAGE ON SCHEMA governance TO senly_data;
GRANT SELECT, INSERT ON governance.audit_event TO senly_data;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_data;
GRANT USAGE ON SCHEMA runtime TO senly_data;
GRANT SELECT (environment_id, organization_id, run_id, purpose, status, business_state,
    created_at) ON runtime.run TO senly_data;
