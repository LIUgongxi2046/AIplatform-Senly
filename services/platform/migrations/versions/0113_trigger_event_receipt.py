from alembic import op

revision = "0113_trigger_event_receipt"
down_revision = "0112_run_original_input"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE runtime.trigger_event (
            environment_id uuid NOT NULL,
            organization_id uuid NOT NULL,
            event_id uuid NOT NULL,
            run_id uuid NOT NULL,
            trigger_id uuid NOT NULL,
            trigger_revision text NOT NULL CHECK (trigger_revision ~ '^[1-9][0-9]*$'),
            source_system_id uuid NOT NULL,
            external_event_id varchar(256) NOT NULL,
            nonce varchar(128) NOT NULL,
            body_digest char(64) NOT NULL CHECK (body_digest ~ '^[a-f0-9]{64}$'),
            document jsonb NOT NULL CHECK (jsonb_typeof(document)='object'),
            PRIMARY KEY (environment_id, organization_id, event_id),
            UNIQUE (environment_id, organization_id, trigger_id, trigger_revision,
                    external_event_id),
            UNIQUE (environment_id, organization_id, source_system_id, nonce),
            UNIQUE (environment_id, organization_id, run_id),
            FOREIGN KEY (environment_id, organization_id, run_id)
                REFERENCES runtime.run(environment_id, organization_id, run_id)
                DEFERRABLE INITIALLY DEFERRED
        );
        ALTER TABLE runtime.trigger_event ENABLE ROW LEVEL SECURITY;
        ALTER TABLE runtime.trigger_event FORCE ROW LEVEL SECURITY;
        CREATE POLICY trigger_event_scope ON runtime.trigger_event USING (
            environment_id = NULLIF(current_setting('senly.environment_id',true), '')::uuid
            AND organization_id = NULLIF(current_setting('senly.organization_id',true), '')::uuid
        );
        CREATE TRIGGER trigger_event_immutable BEFORE UPDATE OR DELETE ON runtime.trigger_event
            FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation();
    """)
    op.execute("""
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_c03_runtime') THEN
                GRANT SELECT, INSERT ON runtime.trigger_event TO senly_c03_runtime;
                REVOKE UPDATE, DELETE ON runtime.trigger_event FROM senly_c03_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='senly_fr07_gateway') THEN
                GRANT SELECT ON runtime.trigger_event TO senly_fr07_gateway;
            END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("已认证触发事件及原 Run 关联不能自动删除")
