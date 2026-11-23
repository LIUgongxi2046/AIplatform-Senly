CREATE ROLE senly_adoption LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA adoption TO senly_adoption;
GRANT SELECT, INSERT, UPDATE ON adoption.adoption_cohort, adoption.adoption_task, adoption.value_record, adoption.support_item, adoption.expansion_review, adoption.command TO senly_adoption;
GRANT USAGE ON SCHEMA governance TO senly_adoption;
GRANT SELECT, INSERT ON governance.audit_event TO senly_adoption;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_adoption;
