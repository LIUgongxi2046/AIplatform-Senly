CREATE ROLE senly_fr02_operations LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA operations TO senly_fr02_operations;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA operations TO senly_fr02_operations;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA operations TO senly_fr02_operations;
GRANT USAGE ON SCHEMA governance TO senly_fr02_operations;
GRANT SELECT, INSERT ON governance.audit_event TO senly_fr02_operations;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_fr02_operations;
