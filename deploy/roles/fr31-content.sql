CREATE ROLE senly_fr31_content LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA content, knowledge TO senly_fr31_content;
GRANT SELECT ON content.source_policy TO senly_fr31_content;
GRANT SELECT, INSERT, UPDATE ON content.upload_session TO senly_fr31_content;
GRANT SELECT, INSERT, UPDATE ON content.upload_write TO senly_fr31_content;
GRANT SELECT, INSERT, UPDATE ON content.promotion TO senly_fr31_content;
GRANT SELECT, INSERT ON content.object_content, content.command TO senly_fr31_content;
GRANT SELECT, INSERT ON knowledge.document_version TO senly_fr31_content;
