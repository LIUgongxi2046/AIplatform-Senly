from alembic import op

revision = "0145_harness_governance"
down_revision = "0144_approval_application_title"
branch_labels = None
depends_on = None

TABLES = (
    "sandbox_profile", "profile_revision", "hook_policy", "hook_decision_record",
    "sandbox_execution_record", "trajectory_snapshot", "online_eval_rule",
    "golden_sample_candidate",
)


def upgrade() -> None:
    op.execute("CREATE SCHEMA harness")
    op.execute("""
        CREATE TABLE harness.sandbox_profile (
            environment_id uuid NOT NULL,
            sandbox_profile_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            runtime_kind varchar(48) NOT NULL CHECK (runtime_kind IN (
                'OSS07_GVISOR_PY312', 'OSS07_GVISOR_DOC', 'OSS07_GVISOR_NODE'
            )),
            image_digest char(64) NOT NULL,
            cpu_millicores integer NOT NULL CHECK (cpu_millicores BETWEEN 250 AND 16000),
            memory_mib integer NOT NULL CHECK (memory_mib BETWEEN 256 AND 65536),
            network_policy varchar(32) NOT NULL CHECK (
                network_policy IN ('EGRESS_DENY', 'ALLOWLIST_ONLY')
            ),
            timeout_sec integer NOT NULL CHECK (timeout_sec BETWEEN 10 AND 1800),
            enabled boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, sandbox_profile_id),
            UNIQUE (environment_id, code)
        )
    """)
    op.execute("""
        CREATE TABLE harness.profile_revision (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            profile_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            name varchar(200) NOT NULL,
            revision varchar(64) NOT NULL,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            status varchar(24) NOT NULL CHECK (status IN (
                'Draft', 'Validating', 'ReviewPending', 'Published', 'Canary', 'Active', 'Disabled'
            )),
            offline_gate_status varchar(16) NOT NULL CHECK (
                offline_gate_status IN ('Pending', 'Passed', 'Failed')
            ),
            canary_pct integer NOT NULL CHECK (canary_pct BETWEEN 0 AND 100),
            max_turns integer NOT NULL CHECK (max_turns BETWEEN 1 AND 100),
            max_tool_calls integer NOT NULL CHECK (max_tool_calls BETWEEN 1 AND 200),
            max_wall_sec integer NOT NULL CHECK (max_wall_sec BETWEEN 10 AND 3600),
            no_progress_limit integer NOT NULL CHECK (no_progress_limit BETWEEN 1 AND 10),
            context_token_budget integer NOT NULL CHECK (
                context_token_budget BETWEEN 1000 AND 2000000
            ),
            sandbox_profile_id uuid NOT NULL,
            hook_policy_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, profile_id),
            UNIQUE (environment_id, organization_id, code, revision),
            FOREIGN KEY (environment_id, sandbox_profile_id)
                REFERENCES harness.sandbox_profile (environment_id, sandbox_profile_id)
        )
    """)
    op.execute("""
        CREATE INDEX idx_harness_profile_active
        ON harness.profile_revision (environment_id, organization_id, status, updated_at DESC)
    """)
    op.execute("""
        CREATE TABLE harness.hook_policy (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            policy_id uuid NOT NULL,
            code varchar(128) NOT NULL,
            name varchar(200) NOT NULL,
            mount_point varchar(32) NOT NULL CHECK (mount_point IN (
                'InputAdmission', 'BeforeModelSend', 'PreToolUse', 'BeforeLocalInput',
                'PostToolUse', 'BeforeAdoption'
            )),
            priority integer NOT NULL CHECK (priority BETWEEN 1 AND 1000),
            scope varchar(32) NOT NULL CHECK (
                scope IN ('ENTERPRISE_MANDATORY', 'ORG_POLICY', 'APP_TEMPLATE')
            ),
            mandatory boolean NOT NULL,
            decision varchar(16) NOT NULL CHECK (decision IN ('Allow', 'Ask', 'Deny')),
            ast_json jsonb NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, policy_id),
            UNIQUE (environment_id, organization_id, code),
            CHECK (scope <> 'ENTERPRISE_MANDATORY' OR mandatory)
        )
    """)
    op.execute("""
        CREATE TABLE harness.hook_decision_record (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            record_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step_id uuid NOT NULL,
            mount_point varchar(32) NOT NULL CHECK (mount_point IN (
                'InputAdmission', 'BeforeModelSend', 'PreToolUse', 'BeforeLocalInput',
                'PostToolUse', 'BeforeAdoption'
            )),
            policy_id uuid NOT NULL,
            policy_version bigint NOT NULL CHECK (policy_version >= 1),
            decision varchar(16) NOT NULL CHECK (decision IN ('Allow', 'Ask', 'Deny')),
            reason_code varchar(64) NOT NULL,
            audit_event_id uuid,
            latency_ms integer NOT NULL CHECK (latency_ms >= 0),
            recorded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, record_id),
            FOREIGN KEY (environment_id, organization_id, run_id, step_id)
                REFERENCES runtime.step (environment_id, organization_id, run_id, step_id),
            FOREIGN KEY (environment_id, organization_id, policy_id)
                REFERENCES harness.hook_policy (environment_id, organization_id, policy_id),
            FOREIGN KEY (environment_id, organization_id, audit_event_id)
                REFERENCES governance.audit_event (environment_id, organization_id, event_id)
        )
    """)
    op.execute("""
        CREATE INDEX idx_hook_decision_run_step
        ON harness.hook_decision_record (environment_id, organization_id, run_id, step_id,
            recorded_at)
    """)
    op.execute("""
        CREATE TABLE harness.sandbox_execution_record (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            job_id uuid NOT NULL,
            sandbox_profile_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step_id uuid NOT NULL,
            exit_code integer,
            cleanup_status varchar(24) NOT NULL CHECK (
                cleanup_status IN ('Pending', 'Cleaned', 'CleanupFailed')
            ),
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            PRIMARY KEY (environment_id, organization_id, job_id),
            FOREIGN KEY (environment_id, sandbox_profile_id)
                REFERENCES harness.sandbox_profile (environment_id, sandbox_profile_id),
            FOREIGN KEY (environment_id, organization_id, run_id, step_id)
                REFERENCES runtime.step (environment_id, organization_id, run_id, step_id)
        )
    """)
    op.execute("""
        CREATE TABLE harness.trajectory_snapshot (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            snapshot_id uuid NOT NULL,
            run_id uuid NOT NULL,
            profile_id uuid NOT NULL,
            profile_revision varchar(64) NOT NULL,
            final_status varchar(24) NOT NULL CHECK (
                final_status IN ('Succeeded', 'Failed', 'Rejected', 'Expired', 'Cancelled')
            ),
            total_tokens integer NOT NULL CHECK (total_tokens >= 0),
            snapshot_checksum char(64) NOT NULL,
            steps_summary jsonb NOT NULL,
            artifact_ref uuid,
            recorded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, snapshot_id),
            UNIQUE (environment_id, organization_id, run_id),
            FOREIGN KEY (environment_id, organization_id, run_id)
                REFERENCES runtime.run (environment_id, organization_id, run_id),
            FOREIGN KEY (environment_id, organization_id, profile_id)
                REFERENCES harness.profile_revision (environment_id, organization_id, profile_id)
        )
    """)
    op.execute("""
        CREATE TABLE harness.online_eval_rule (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            rule_id uuid NOT NULL,
            application_id uuid NOT NULL,
            sample_rate_pct integer NOT NULL CHECK (sample_rate_pct BETWEEN 1 AND 100),
            daily_token_budget integer NOT NULL CHECK (daily_token_budget >= 1000),
            used_tokens_today integer NOT NULL DEFAULT 0 CHECK (used_tokens_today >= 0),
            budget_day date NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            PRIMARY KEY (environment_id, organization_id, rule_id)
        )
    """)
    op.execute("""
        CREATE TABLE harness.golden_sample_candidate (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            candidate_id uuid NOT NULL,
            source_run_id uuid NOT NULL,
            score numeric(8,4) NOT NULL,
            sanitized_confirmed boolean NOT NULL CHECK (sanitized_confirmed),
            sanitized_input_preview text NOT NULL,
            expected_behavior text NOT NULL,
            target_dataset_id uuid NOT NULL,
            target_draft_revision varchar(64),
            status varchar(32) NOT NULL CHECK (
                status IN ('SanitizedCandidate', 'ApprovedForDataset', 'Rejected')
            ),
            reviewer_id uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, candidate_id),
            FOREIGN KEY (environment_id, organization_id, source_run_id)
                REFERENCES runtime.run (environment_id, organization_id, run_id)
        )
    """)
    environment = "environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid"
    organization = (
        "organization_id = NULLIF(current_setting('senly.organization_id', true), '')::uuid"
    )
    for table in TABLES:
        relation = f"harness.{table}"
        scope = environment if table == "sandbox_profile" else f"{environment} AND {organization}"
        op.execute(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {relation} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_rows ON {relation} USING ({scope}) WITH CHECK ({scope})")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="harness")
    op.execute("DROP SCHEMA harness")
