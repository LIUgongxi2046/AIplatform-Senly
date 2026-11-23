CREATE ROLE senly_context LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA context TO senly_context;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA context TO senly_context;
REVOKE UPDATE, DELETE ON context.data_processing_policy FROM senly_context;
GRANT EXECUTE ON FUNCTION context.lock_data_processing_policy(uuid, uuid, boolean) TO senly_context;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA context TO senly_context;
GRANT USAGE ON SCHEMA governance TO senly_context;
GRANT SELECT, INSERT ON governance.audit_event TO senly_context;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_context;
