SELECT 'acceptance.verification_item' AS resource, count(*) AS rows,
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) AS digest
FROM acceptance.verification_item t
UNION ALL SELECT 'acceptance.acceptance', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM acceptance.acceptance t
UNION ALL SELECT 'adoption.adoption_cohort', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM adoption.adoption_cohort t
UNION ALL SELECT 'data.source_connection', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.source_connection t
UNION ALL SELECT 'opportunities.planning_scene', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.planning_scene t
UNION ALL SELECT 'opportunities.service_request', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.service_request t
UNION ALL SELECT 'suppliers.supplier_profile', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM suppliers.supplier_profile t
UNION ALL SELECT 'pharmacy.pharmacy_material', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM pharmacy.pharmacy_material t
UNION ALL SELECT 'fulfillment.source_request', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.source_request t
UNION ALL SELECT 'fulfillment.fulfillment_record', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.fulfillment_record t
UNION ALL SELECT 'acceptance.handover', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM acceptance.handover t
UNION ALL SELECT 'adoption.value_record', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM adoption.value_record t
UNION ALL SELECT 'data.sync_batch', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.sync_batch t
UNION ALL SELECT 'data.sync_evidence', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.sync_evidence t
UNION ALL SELECT 'data.sync_rejection', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.sync_rejection t
UNION ALL SELECT 'data.source_quality_rule', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.source_quality_rule t
UNION ALL SELECT 'data.data_consumer', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.data_consumer t
UNION ALL SELECT 'data.data_table', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.data_table t
UNION ALL SELECT 'data.data_record', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.data_record t
UNION ALL SELECT 'data.data_table_candidate', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.data_table_candidate t
UNION ALL SELECT 'data.sync_checkpoint', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.sync_checkpoint t
UNION ALL SELECT 'data.structure_change', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM data.structure_change t
UNION ALL SELECT 'opportunities.scene_evidence', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.scene_evidence t
UNION ALL SELECT 'opportunities.scene_score', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.scene_score t
UNION ALL SELECT 'opportunities.scene_review', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.scene_review t
UNION ALL SELECT 'opportunities.scene_roadmap', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.scene_roadmap t
UNION ALL SELECT 'opportunities.scene_exit', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.scene_exit t
UNION ALL SELECT 'opportunities.service_request_revision', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM opportunities.service_request_revision t
UNION ALL SELECT 'suppliers.supplier_material', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM suppliers.supplier_material t
UNION ALL SELECT 'suppliers.supplier_review', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM suppliers.supplier_review t
UNION ALL SELECT 'suppliers.supplier_submission', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM suppliers.supplier_submission t
UNION ALL SELECT 'pharmacy.pharmacy_task', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM pharmacy.pharmacy_task t
UNION ALL SELECT 'pharmacy.pharmacy_review', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM pharmacy.pharmacy_review t
UNION ALL SELECT 'fulfillment.source_document', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.source_document t
UNION ALL SELECT 'fulfillment.execution_event', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.execution_event t
UNION ALL SELECT 'fulfillment.receipt_evidence', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.receipt_evidence t
UNION ALL SELECT 'fulfillment.fulfillment_event', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.fulfillment_event t
UNION ALL SELECT 'fulfillment.difference_record', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.difference_record t
UNION ALL SELECT 'fulfillment.completion_review', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM fulfillment.completion_review t
ORDER BY resource;
