CREATE ROLE senly_fr08_knowledge LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA knowledge TO senly_fr08_knowledge;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA knowledge TO senly_fr08_knowledge;
GRANT DELETE ON knowledge.chunk, knowledge.favorite TO senly_fr08_knowledge;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA knowledge TO senly_fr08_knowledge;
GRANT USAGE ON SCHEMA governance TO senly_fr08_knowledge;
GRANT SELECT, INSERT ON governance.audit_event TO senly_fr08_knowledge;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_fr08_knowledge;
