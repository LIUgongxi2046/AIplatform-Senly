import sqlalchemy as sa
from alembic import op

revision = "0101_action_receipt_state"
down_revision = "0100_action_receipt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "action_receipt", sa.Column("source_state", sa.String(256)), schema="integration"
    )
    op.add_column(
        "action_receipt", sa.Column("received_at", sa.DateTime(timezone=True)), schema="integration"
    )
    op.execute("""
        WITH source_states(label, state) AS (VALUES
            ('待出库', 'PendingOutbound'), ('运输中', 'Shipped'),
            ('部分签收', 'PartiallyReceived'), ('已签收', 'Received'),
            ('已完成', 'Completed'), ('已取消', 'Cancelled')
        )
        UPDATE integration.action_receipt AS receipt
        SET source_state = source_states.state, received_at = evidence.result_at
        FROM fulfillment.receipt_evidence AS evidence
        JOIN fulfillment.execution_event AS event
          ON event.environment_id = evidence.environment_id
         AND event.organization_id = evidence.organization_id
         AND event.request_id = evidence.request_id
         AND event.source_event_id = evidence.source_event_id
         AND event.occurred_at = evidence.result_at
         AND event.applied
         AND event.kind IN ('request.accepted', 'request.queried')
        JOIN source_states ON source_states.label = event.state_label
        WHERE receipt.environment_id::text = evidence.environment_id
          AND receipt.organization_id::text = evidence.organization_id
          AND receipt.action_id::text = evidence.request_id
          AND receipt.payload_ref::text = evidence.evidence_id
          AND receipt.source_event_id = evidence.source_event_id
          AND receipt.source_version = event.source_version
    """)
    op.alter_column("action_receipt", "source_state", nullable=False, schema="integration")
    op.alter_column("action_receipt", "received_at", nullable=False, schema="integration")
    op.create_check_constraint(
        "action_receipt_source_state", "action_receipt", "length(btrim(source_state)) > 0",
        schema="integration",
    )
    op.execute("""
        DO $block$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_c03_runtime') THEN
            GRANT USAGE ON SCHEMA integration TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, action_id, run_id, step_id,
                          status, version) ON integration.action_intent TO senly_c03_runtime;
            GRANT SELECT (environment_id, organization_id, action_id, source_event_id,
                          source_version, source_state, received_at)
                ON integration.action_receipt TO senly_c03_runtime;
        END IF;
        END $block$
    """)


def downgrade() -> None:
    raise RuntimeError("动作回执的来源状态和时间不允许自动删除")
