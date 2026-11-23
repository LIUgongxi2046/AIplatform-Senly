SELECT count(*) AS rows,
       md5(coalesce(string_agg((to_jsonb(t)-'handoff_id')::text, ''
           ORDER BY (to_jsonb(t)-'handoff_id')::text), '')) AS digest
FROM cases.business_event t;
