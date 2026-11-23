SELECT 'managed_resource' AS resource, count(*) AS rows,
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) AS digest
FROM identity.managed_resource t
UNION ALL
SELECT 'verification_source_revision', count(*),
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), ''))
FROM identity.verification_source_revision t
ORDER BY resource;
