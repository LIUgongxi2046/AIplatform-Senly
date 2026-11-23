CREATE ROLE senly_pharmacy LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA pharmacy TO senly_pharmacy;
GRANT SELECT, INSERT, UPDATE ON pharmacy.pharmacy_task, pharmacy.pharmacy_material, pharmacy.pharmacy_review, pharmacy.command TO senly_pharmacy;
GRANT USAGE ON SCHEMA governance TO senly_pharmacy;
GRANT SELECT, INSERT ON governance.audit_event TO senly_pharmacy;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_pharmacy;
