GRANT USAGE ON SCHEMA runtime TO senly_fr31_content;
GRANT SELECT ON runtime.run, runtime.step, runtime.job, runtime.wait, runtime.step_attempt,
    runtime.stream_head, runtime.stream_cursor, runtime.resource_projection, runtime.result
    TO senly_fr31_content;
GRANT INSERT ON runtime.run, runtime.step, runtime.job, runtime.stream_head,
    runtime.stream_cursor, runtime.stream_event, runtime.outbox, runtime.result,
    runtime.resource_projection, runtime.checkpoint TO senly_fr31_content;
GRANT UPDATE (status, finished_at, version) ON runtime.run TO senly_fr31_content;
GRANT UPDATE (status, version) ON runtime.step TO senly_fr31_content;
GRANT UPDATE (status, available_at) ON runtime.job TO senly_fr31_content;
GRANT UPDATE (sequence, cursor, expires_at) ON runtime.stream_head TO senly_fr31_content;
GRANT UPDATE (version, result_ref, sequence) ON runtime.resource_projection TO senly_fr31_content;
