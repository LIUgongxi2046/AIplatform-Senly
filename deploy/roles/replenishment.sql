CREATE ROLE senly_replenishment LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA replenishment TO senly_replenishment;
GRANT SELECT, INSERT, UPDATE ON replenishment.forecast_profile, replenishment.plan, replenishment.command TO senly_replenishment;
GRANT USAGE ON SCHEMA governance TO senly_replenishment;
GRANT SELECT, INSERT ON governance.audit_event TO senly_replenishment;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_replenishment;
