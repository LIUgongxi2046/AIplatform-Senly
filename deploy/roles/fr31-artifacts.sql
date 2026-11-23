GRANT SELECT, INSERT ON assets.artifact_version, assets.artifact_read TO senly_fr31_assets;
GRANT SELECT, INSERT, UPDATE ON assets.delivery TO senly_fr31_assets;
GRANT USAGE ON SCHEMA content TO senly_fr31_assets;
GRANT SELECT(environment_id, organization_id, object_id, media_type, checksum)
ON content.object_content TO senly_fr31_assets;
