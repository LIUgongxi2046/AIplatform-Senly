CREATE ROLE senly_acceptance LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA acceptance TO senly_acceptance;
GRANT SELECT, INSERT, UPDATE ON acceptance.acceptance, acceptance.verification_item, acceptance.handover, acceptance.command TO senly_acceptance;
GRANT USAGE ON SCHEMA governance TO senly_acceptance;
GRANT SELECT, INSERT ON governance.audit_event TO senly_acceptance;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_acceptance;
