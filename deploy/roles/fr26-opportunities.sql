CREATE ROLE senly_fr26_opportunities LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA opportunities TO senly_fr26_opportunities;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA opportunities TO senly_fr26_opportunities;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA opportunities TO senly_fr26_opportunities;
GRANT USAGE ON SCHEMA governance TO senly_fr26_opportunities;
GRANT SELECT, INSERT ON governance.audit_event TO senly_fr26_opportunities;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_fr26_opportunities;
