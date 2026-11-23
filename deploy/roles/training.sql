CREATE ROLE senly_training LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA training TO senly_training;
GRANT SELECT, INSERT, UPDATE ON training.course, training.enrollment, training.attempt,
    training.command TO senly_training;
GRANT USAGE ON SCHEMA governance TO senly_training;
GRANT SELECT, INSERT ON governance.audit_event TO senly_training;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_training;
