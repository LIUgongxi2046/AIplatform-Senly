from alembic import op

revision = "0149_governance_wiring"
down_revision = "0148_ontology_governance_runtime"
branch_labels = None
depends_on = None

TABLES = ("harness_profile_binding", "online_eval_task")


def upgrade() -> None:
    op.execute("""
        ALTER TABLE harness.profile_revision
            ADD COLUMN offline_evaluation_id uuid,
            ADD COLUMN reviewed_by uuid CHECK (reviewed_by <> created_by),
            ADD COLUMN fixed_hook_policies jsonb NOT NULL DEFAULT '[]'::jsonb
                CHECK (jsonb_typeof(fixed_hook_policies) = 'array'),
            ADD CONSTRAINT harness_profile_offline_evaluation
                FOREIGN KEY (environment_id, organization_id, offline_evaluation_id)
                REFERENCES quality.evaluation (environment_id, organization_id, evaluation_id);

        ALTER TABLE harness.hook_decision_record
            ALTER COLUMN policy_id DROP NOT NULL,
            ALTER COLUMN policy_version DROP NOT NULL,
            ADD COLUMN replay_facts jsonb
                CHECK (replay_facts IS NULL OR jsonb_typeof(replay_facts) = 'object'),
            ADD CONSTRAINT harness_hook_policy_pointer
                CHECK ((policy_id IS NULL) = (policy_version IS NULL));

        ALTER TABLE ontology.lineage_edge
            ADD COLUMN blocked_at timestamptz,
            ADD COLUMN revalidation_evaluation_id uuid,
            ADD CONSTRAINT lineage_revalidation_evaluation_scope
                FOREIGN KEY (environment_id, organization_id, revalidation_evaluation_id)
                REFERENCES quality.evaluation (environment_id, organization_id, evaluation_id);
        UPDATE ontology.lineage_edge SET blocked_at=now()
            WHERE revalidation_state='REVALIDATION_REQUIRED';

        CREATE TABLE harness.harness_profile_binding (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            application_id uuid NOT NULL,
            active_profile_id uuid NOT NULL,
            canary_profile_id uuid CHECK (canary_profile_id <> active_profile_id),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            PRIMARY KEY (environment_id, organization_id, application_id),
            FOREIGN KEY (environment_id, organization_id, application_id)
                REFERENCES catalog.application (environment_id, organization_id, application_id),
            FOREIGN KEY (environment_id, organization_id, active_profile_id)
                REFERENCES harness.profile_revision (environment_id, organization_id, profile_id),
            FOREIGN KEY (environment_id, organization_id, canary_profile_id)
                REFERENCES harness.profile_revision (environment_id, organization_id, profile_id)
        );

        ALTER TABLE harness.online_eval_rule
            ADD COLUMN target_dataset_id uuid,
            ADD COLUMN minimum_score numeric(8,4) NOT NULL DEFAULT 1
                CHECK (minimum_score BETWEEN 0 AND 1);

        CREATE TABLE harness.online_eval_task (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            task_id uuid NOT NULL,
            snapshot_id uuid NOT NULL,
            rule_id uuid NOT NULL,
            rule_version bigint NOT NULL CHECK (rule_version > 0),
            status varchar(20) NOT NULL DEFAULT 'Pending'
                CHECK (status IN ('Pending', 'Skipped', 'Completed', 'Failed')),
            reserved_tokens integer NOT NULL DEFAULT 0 CHECK (reserved_tokens >= 0),
            score numeric(8,4),
            candidate_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz,
            PRIMARY KEY (environment_id, organization_id, task_id),
            UNIQUE (environment_id, organization_id, snapshot_id, rule_id),
            FOREIGN KEY (environment_id, organization_id, snapshot_id)
                REFERENCES harness.trajectory_snapshot (
                    environment_id, organization_id, snapshot_id
                ),
            FOREIGN KEY (environment_id, organization_id, rule_id)
                REFERENCES harness.online_eval_rule (environment_id, organization_id, rule_id),
            FOREIGN KEY (environment_id, organization_id, candidate_id)
                REFERENCES harness.golden_sample_candidate (
                    environment_id, organization_id, candidate_id
                )
        );
        CREATE INDEX harness_pending_online_tasks
            ON harness.online_eval_task (environment_id, organization_id, created_at, task_id)
            WHERE status = 'Pending';

        CREATE TABLE plugins.mcp_reviewed_baseline (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            mcp_service_id varchar(36) NOT NULL,
            installation_id uuid NOT NULL,
            snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
            reviewed_by uuid NOT NULL,
            reviewed_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (environment_id, organization_id, mcp_service_id),
            FOREIGN KEY (environment_id, organization_id, installation_id)
                REFERENCES plugins.plugin_installation (
                    environment_id, organization_id, installation_id
                )
        );
        ALTER TABLE plugins.mcp_drift_record
            DROP CONSTRAINT mcp_drift_record_drift_kind_check,
            ADD CONSTRAINT mcp_drift_record_drift_kind_check CHECK (
                drift_kind IN ('TOOL_ADDED_REMOVED', 'SCHEMA_CHANGED', 'DESCRIPTION_TAMPERED',
                               'DISCOVERY_UNAVAILABLE')
            );
        ALTER TABLE plugins.plugin_installation
            ADD COLUMN application_id uuid,
            ADD CONSTRAINT plugin_installation_application_scope
                FOREIGN KEY (environment_id, organization_id, application_id)
                REFERENCES catalog.application (environment_id, organization_id, application_id);
        CREATE INDEX plugin_installation_by_application ON plugins.plugin_installation
            (environment_id, organization_id, application_id) WHERE application_id IS NOT NULL;
    """)
    for relation in (*[f"harness.{table}" for table in TABLES], "plugins.mcp_reviewed_baseline"):
        op.execute(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {relation} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY scoped_rows ON {relation} USING (
                environment_id = NULLIF(current_setting('senly.environment_id', true), '')::uuid
                AND organization_id = NULLIF(
                    current_setting('senly.organization_id', true), ''
                )::uuid
            )
        """)


def downgrade() -> None:
    op.drop_table("mcp_reviewed_baseline", schema="plugins")
    for table in reversed(TABLES):
        op.drop_table(table, schema="harness")
    op.execute("""
        ALTER TABLE plugins.mcp_drift_record
            DROP CONSTRAINT mcp_drift_record_drift_kind_check,
            ADD CONSTRAINT mcp_drift_record_drift_kind_check CHECK (
                drift_kind IN ('TOOL_ADDED_REMOVED', 'SCHEMA_CHANGED', 'DESCRIPTION_TAMPERED')
            );
        ALTER TABLE plugins.plugin_installation DROP COLUMN application_id;
        ALTER TABLE ontology.lineage_edge
            DROP CONSTRAINT lineage_revalidation_evaluation_scope,
            DROP COLUMN revalidation_evaluation_id,
            DROP COLUMN blocked_at;
        ALTER TABLE harness.online_eval_rule
            DROP COLUMN target_dataset_id,
            DROP COLUMN minimum_score;
        ALTER TABLE harness.hook_decision_record
            DROP CONSTRAINT harness_hook_policy_pointer,
            DROP COLUMN replay_facts,
            ALTER COLUMN policy_id SET NOT NULL,
            ALTER COLUMN policy_version SET NOT NULL;
        ALTER TABLE harness.profile_revision
            DROP CONSTRAINT harness_profile_offline_evaluation,
            DROP COLUMN fixed_hook_policies,
            DROP COLUMN reviewed_by,
            DROP COLUMN offline_evaluation_id;
    """)
