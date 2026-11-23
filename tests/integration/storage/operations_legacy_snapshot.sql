SELECT 'inventory_exception' AS resource, count(*) AS rows,
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) AS digest
FROM operations.inventory_exception t
UNION ALL
SELECT 'inventory_recommendation', count(*),
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), ''))
FROM operations.inventory_recommendation t
UNION ALL
SELECT 'approval_application', count(*),
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), ''))
FROM operations.approval_application t
ORDER BY resource;
