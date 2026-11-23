from alembic import op

revision = "0114_cron_schedule"
down_revision = "0113_trigger_event_receipt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.cron_schedule (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            trigger_id uuid NOT NULL,
            trigger_revision text NOT NULL CHECK (trigger_revision ~ '^[1-9][0-9]*$'),
            application_id uuid NOT NULL,
            manifest_id uuid NOT NULL,
            node_key varchar(128) NOT NULL CHECK (node_key LIKE 'trigger-%'),
            publication_digest char(64) NOT NULL CHECK (publication_digest ~ '^[a-f0-9]{64}$'),
            cron varchar(128) NOT NULL,
            timezone varchar(64) NOT NULL,
            next_run_at timestamptz,
            recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            PRIMARY KEY (environment_id, organization_id, trigger_id, trigger_revision)
        );
        CREATE INDEX cron_schedule_application ON runtime.cron_schedule
            (environment_id, organization_id, application_id, manifest_id, node_key,
             recorded_at DESC);

        CREATE TABLE runtime.cron_occurrence (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            trigger_id uuid NOT NULL,
            trigger_revision text NOT NULL,
            scheduled_at timestamptz NOT NULL,
            window_ends_at timestamptz NOT NULL CHECK (window_ends_at > scheduled_at),
            disposition text NOT NULL CHECK (disposition IN
                ('CREATED','MISSED','REJECTED','SKIPPED_OVERLAP','CANCELLED')),
            decision_code text NOT NULL,
            decided_at timestamptz NOT NULL,
            run_id uuid,
            PRIMARY KEY (environment_id, organization_id, occurrence_id),
            UNIQUE (environment_id, organization_id, trigger_id, trigger_revision, scheduled_at),
            UNIQUE (environment_id, organization_id, run_id),
            FOREIGN KEY (environment_id, organization_id, trigger_id, trigger_revision)
                REFERENCES runtime.cron_schedule,
            FOREIGN KEY (environment_id, organization_id, run_id)
                REFERENCES runtime.run(environment_id, organization_id, run_id),
            CHECK ((disposition = 'CREATED') = (run_id IS NOT NULL))
        );
        ALTER TABLE runtime.cron_schedule ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.cron_schedule FORCE ROW LEVEL SECURITY;
        ALTER TABLE runtime.cron_occurrence ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.cron_occurrence FORCE ROW LEVEL SECURITY;
        CREATE POLICY cron_schedule_scope ON runtime.cron_schedule USING (
            environment_id = NULLIF(current_setting('senly.environment_id',true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id',true), '')::uuid
        );
        CREATE POLICY cron_occurrence_scope ON runtime.cron_occurrence USING (
            environment_id = NULLIF(current_setting('senly.environment_id',true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id',true), '')::uuid
        );
        CREATE TRIGGER cron_occurrence_immutable BEFORE UPDATE OR DELETE ON runtime.cron_occurrence
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();

        CREATE FUNCTION metering.cron_budget_allows(uuid, uuid, uuid, text, numeric)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $body$
            WITH RECURSIVE ancestry(scope_id,parent_scope_id) AS (
                SELECT b.scope_id,b.parent_scope_id FROM metering.budget_scope b
                WHERE b.environment_id=$1 AND b.organization_id=$2 AND b.scope_id=$3
                  AND $1=NULLIF(current_setting('senly.environment_id',true),'')::uuid
                  AND $2=NULLIF(current_setting('senly.organization_id',true),'')::uuid
                UNION
                SELECT parent.scope_id,parent.parent_scope_id FROM metering.budget_scope parent
                JOIN ancestry a ON a.parent_scope_id=parent.scope_id
                WHERE parent.environment_id=$1 AND parent.organization_id=$2
            ), locked AS MATERIALIZED (
                SELECT b.state,b.valid_from,b.valid_until,b.currency,b.limit_amount,
                       b.confirmed_amount,b.reserved_amount FROM metering.budget_scope b
                JOIN ancestry a ON a.scope_id=b.scope_id
                WHERE b.environment_id=$1 AND b.organization_id=$2
                ORDER BY b.scope_id FOR SHARE OF b
            )
            SELECT COALESCE(bool_and(
                state='Active' AND statement_timestamp() >= valid_from
                AND statement_timestamp() < valid_until AND currency=$4 AND $5 >= 0
                AND limit_amount-confirmed_amount-reserved_amount >= $5
            ),false) FROM locked;
        $body$;
        REVOKE ALL ON FUNCTION metering.cron_budget_allows(uuid,uuid,uuid,text,numeric) FROM PUBLIC;
    """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON runtime.cron_schedule, runtime.cron_occurrence
                    TO senly_c03_runtime;
                GRANT UPDATE (next_run_at) ON runtime.cron_schedule TO senly_c03_runtime;
                GRANT USAGE ON SCHEMA metering TO senly_c03_runtime;
                GRANT EXECUTE ON FUNCTION metering.cron_budget_allows(uuid,uuid,uuid,text,numeric)
                    TO senly_c03_runtime;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("已登记的 Cron 发生记录及关联任务不能自动删除")
