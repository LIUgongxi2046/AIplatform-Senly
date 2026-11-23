GRANT USAGE ON SCHEMA catalog, quality TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION catalog.read_evaluation_candidate(uuid,text),
    catalog.read_evaluation_workflow(uuid,text),
    assets.quality_project_exists(uuid,text) TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION assets.quality_project_exists(uuid,text) TO senly_fr31_assets;
GRANT SELECT, INSERT ON quality.evaluation, quality.evaluation_result TO senly_c03_runtime;
GRANT SELECT, INSERT ON catalog.application_review TO senly_c03_runtime;
GRANT SELECT, INSERT ON catalog.release_manifest, catalog.release_pointer TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION catalog.lock_launch_release(uuid,uuid,text,boolean)
    TO senly_c03_runtime;
GRANT EXECUTE ON FUNCTION catalog.lock_application_review_candidate(uuid,bigint,text)
    TO senly_c03_runtime;
