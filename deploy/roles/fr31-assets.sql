CREATE ROLE senly_fr31_assets LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA assets TO senly_fr31_assets;
GRANT SELECT, INSERT ON assets.content, assets.validation, assets.decision, assets.command TO senly_fr31_assets;
GRANT SELECT, INSERT, UPDATE ON assets.revision TO senly_fr31_assets;
GRANT EXECUTE ON FUNCTION assets.read_published_skill_package(uuid, uuid, uuid, text)
    TO senly_fr31_assets;
GRANT USAGE ON SCHEMA content TO senly_fr31_assets;
GRANT EXECUTE ON FUNCTION content.lock_skill_original(
    uuid, uuid, uuid, bigint, uuid, uuid, uuid, text, text, text, bigint
) TO senly_fr31_assets;
GRANT SELECT ON content.source_current, content.source_license, content.source_acl,
    content.retention_rule TO senly_fr31_assets;
GRANT UPDATE (source_id) ON content.source_current, content.source_license, content.source_acl
    TO senly_fr31_assets;
GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_fr31_assets;
GRANT USAGE ON SCHEMA ontology TO senly_fr31_assets;
GRANT SELECT (environment_id, organization_id, rule_id, version, status, definition)
    ON ontology.rule_definition TO senly_fr31_assets;
GRANT USAGE ON SCHEMA identity TO senly_fr31_assets;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_fr31_assets;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_fr31_assets;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_fr31_assets;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_fr31_assets;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text), identity.lock_session(uuid, text),
    identity.lock_token_revocation(uuid, text, text) TO senly_fr31_assets;
