CREATE ROLE senly_suppliers LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA suppliers TO senly_suppliers;
GRANT SELECT, INSERT, UPDATE ON suppliers.supplier_profile, suppliers.supplier_material, suppliers.supplier_review, suppliers.supplier_submission, suppliers.command TO senly_suppliers;
GRANT USAGE ON SCHEMA governance TO senly_suppliers;
GRANT SELECT, INSERT ON governance.audit_event TO senly_suppliers;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_suppliers;
