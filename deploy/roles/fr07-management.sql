GRANT SELECT, INSERT, UPDATE ON metering.budget_adjustment TO senly_fr07_gateway;
GRANT SELECT, INSERT, UPDATE ON metering.budget_command TO senly_fr07_gateway;
GRANT USAGE ON SCHEMA governance TO senly_fr07_gateway;
GRANT SELECT, INSERT ON governance.audit_event TO senly_fr07_gateway;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_fr07_gateway;
GRANT SELECT, INSERT ON model_gateway.verification_review TO senly_fr07_gateway;
REVOKE UPDATE, DELETE ON model_gateway.verification_review FROM senly_fr07_gateway;
