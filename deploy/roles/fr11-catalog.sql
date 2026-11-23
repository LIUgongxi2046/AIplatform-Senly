CREATE ROLE senly_fr11_catalog LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA catalog, identity, model_gateway TO senly_fr11_catalog;
GRANT EXECUTE ON FUNCTION identity.workflow_package_reference(uuid,uuid,text) TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, model_id, revision)
    ON model_gateway.model_revision TO senly_fr11_catalog;
GRANT USAGE ON SCHEMA assets, knowledge, tooling TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, asset_id, revision, kind, status,
    asset_revision_id, schema_version, project_id, content_ref, checksum)
    ON assets.revision TO senly_fr11_catalog;
GRANT EXECUTE ON FUNCTION assets.append_application_workflow(uuid,uuid,jsonb,text,uuid,uuid),
    assets.create_initial_application_workflow(uuid,uuid,jsonb,text,uuid,uuid),
    assets.read_application_workflow(uuid,bigint) TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, content_id, kind, schema_version)
    ON assets.content TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, doc_id, scope, owner_id, status, classification,
    valid_from, valid_until, current_revision, published_revision)
    ON knowledge.document TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, doc_id, revision)
    ON knowledge.document_revision TO senly_fr11_catalog;
GRANT SELECT (environment_id, organization_id, resource_id, revision, mode, status, credential_ref)
    ON tooling.tool TO senly_fr11_catalog;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA catalog TO senly_fr11_catalog;
REVOKE INSERT ON catalog.application_review, catalog.release_manifest, catalog.release_pointer
    FROM senly_fr11_catalog;
GRANT UPDATE (version) ON catalog.project, catalog.application TO senly_fr11_catalog;
GRANT SELECT ON identity.principal, identity.external_identity, identity.membership,
    identity.resource_grant TO senly_fr11_catalog;
GRANT SELECT (environment_id, session_digest, principal_id, authentication_version,
    expires_at, revoked_at) ON identity.session TO senly_fr11_catalog;
GRANT SELECT (environment_id, session_digest, principal_id, scope_id, scope_version,
    organization_id, membership_id, position_id, purpose, policy_version, selected_at, expires_at)
    ON identity.session_scope TO senly_fr11_catalog;
GRANT SELECT (environment_id, issuer, token_digest) ON identity.revoked_token TO senly_fr11_catalog;
GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid),
    identity.lock_external_identity(uuid, text, text), identity.lock_session(uuid, text),
    identity.lock_token_revocation(uuid, text, text) TO senly_fr11_catalog;
