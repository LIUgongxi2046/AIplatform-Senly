CREATE ROLE senly_support LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA support TO senly_support;
GRANT SELECT, INSERT, UPDATE ON support.ticket, support.ticket_event, support.reply, support.command TO senly_support;
GRANT USAGE ON SCHEMA governance TO senly_support;
GRANT SELECT, INSERT ON governance.audit_event TO senly_support;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_support;
