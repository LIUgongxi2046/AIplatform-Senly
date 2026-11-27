CREATE ROLE senly_recall LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA recall TO senly_recall;
GRANT SELECT, INSERT, UPDATE ON recall.notice, recall.store_task, recall.command TO senly_recall;
GRANT USAGE ON SCHEMA governance TO senly_recall;
GRANT SELECT, INSERT ON governance.audit_event TO senly_recall;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_recall;
