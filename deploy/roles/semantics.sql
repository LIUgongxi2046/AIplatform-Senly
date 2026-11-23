CREATE ROLE senly_semantics LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA semantics TO senly_semantics;
GRANT SELECT, INSERT, UPDATE ON semantics.metric_definition, semantics.object_mapping,
    semantics.command TO senly_semantics;
GRANT USAGE ON SCHEMA governance TO senly_semantics;
GRANT SELECT, INSERT ON governance.audit_event TO senly_semantics;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_semantics;
