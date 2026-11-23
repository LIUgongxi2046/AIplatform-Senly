GRANT SELECT ON content.source_revision, content.source_current, content.source_license,
    content.retention_rule, content.source_acl TO senly_fr31_content;
GRANT UPDATE(source_id) ON content.source_current, content.source_license, content.source_acl
    TO senly_fr31_content;
GRANT UPDATE(retention_policy_id) ON content.retention_rule TO senly_fr31_content;
GRANT UPDATE(doc_id) ON knowledge.document_version TO senly_fr31_content;
