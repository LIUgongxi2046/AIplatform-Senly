GRANT USAGE ON SCHEMA governance TO senly_c08_identity;
GRANT USAGE ON SCHEMA assets TO senly_c08_identity;
GRANT SELECT ON assets.revision, assets.content, assets.validation TO senly_c08_identity;
GRANT UPDATE (asset_revision_id) ON assets.revision TO senly_c08_identity;
GRANT USAGE ON SCHEMA model_gateway TO senly_c08_identity;
GRANT SELECT (environment_id, organization_id, model_id, version, revision, status, document)
    ON model_gateway.model_resource TO senly_c08_identity;
GRANT UPDATE (model_id) ON model_gateway.model_resource TO senly_c08_identity;
GRANT EXECUTE ON FUNCTION identity.lock_directory_exclusive(uuid, uuid, text) TO senly_c08_identity;
GRANT EXECUTE ON FUNCTION identity.lock_directory_shared(uuid, uuid, text) TO senly_c08_identity;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text),
    identity.lock_token_revocation(uuid, text, text), identity.lock_session(uuid, text)
    TO senly_c08_identity;
GRANT SELECT, INSERT ON identity.verification_source_revision TO senly_c08_identity;
GRANT SELECT, INSERT ON identity.access_verification_source_revision TO senly_c08_identity;
GRANT SELECT, INSERT ON governance.audit_event TO senly_c08_identity;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_c08_identity;
