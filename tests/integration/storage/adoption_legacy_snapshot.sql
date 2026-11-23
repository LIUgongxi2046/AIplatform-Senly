SELECT 'adoption_cohort' AS resource, count(*) AS rows,
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) AS digest
FROM adoption.adoption_cohort t
UNION ALL
SELECT 'adoption_task', count(*),
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), ''))
FROM adoption.adoption_task t
UNION ALL
SELECT 'support_item', count(*),
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), ''))
FROM adoption.support_item t
ORDER BY resource;
