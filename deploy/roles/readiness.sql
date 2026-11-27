CREATE ROLE senly_readiness LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA readiness TO senly_readiness;
GRANT SELECT, INSERT, UPDATE ON readiness.use_case, readiness.readiness_record, readiness.resource_decision, readiness.command TO senly_readiness;
GRANT USAGE ON SCHEMA governance TO senly_readiness;
GRANT SELECT, INSERT ON governance.audit_event TO senly_readiness;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_readiness;
