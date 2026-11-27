CREATE ROLE senly_membership LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA membership TO senly_membership;
GRANT SELECT, INSERT, UPDATE ON membership.member_consent, membership.campaign, membership.outreach_request, membership.command TO senly_membership;
GRANT USAGE ON SCHEMA governance TO senly_membership;
GRANT SELECT, INSERT ON governance.audit_event TO senly_membership;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_membership;
