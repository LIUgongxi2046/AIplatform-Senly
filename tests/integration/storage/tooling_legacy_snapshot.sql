SELECT 'tool' AS resource, count(*) AS rows,
       md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) AS digest
FROM tooling.tool t
UNION ALL SELECT 'tool_version', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.tool_version t
UNION ALL SELECT 'call_record', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.call_record t
UNION ALL SELECT 'api_registry', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.api_registry t
UNION ALL SELECT 'api_version', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.api_version t
UNION ALL SELECT 'access_grant', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.access_grant t
UNION ALL SELECT 'mcp_service', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.mcp_service t
UNION ALL SELECT 'mcp_capability', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.mcp_capability t
UNION ALL SELECT 'verification_run', count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text), '')) FROM tooling.verification_run t
ORDER BY resource;
