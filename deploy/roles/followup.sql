CREATE ROLE senly_followup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA followup TO senly_followup;
GRANT SELECT, INSERT, UPDATE ON followup.task, followup.event, followup.command TO senly_followup;
GRANT USAGE ON SCHEMA governance TO senly_followup;
GRANT SELECT, INSERT ON governance.audit_event TO senly_followup;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_followup;
