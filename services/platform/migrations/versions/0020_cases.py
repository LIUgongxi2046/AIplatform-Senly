from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020_cases"
down_revision = "0019_source_registry"
branch_labels = None
depends_on = None


TABLES = (
    "business_case",
    "work_item",
    "handoff",
    "case_run",
    "resource_revision",
    "command",
    "business_event",
    "notification_outbox",
    "work_dependency",
)


def identity_columns(key: str) -> tuple[sa.Column[Any], ...]:
    return (
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column(key, sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def case_reference() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["environment_id", "organization_id", "case_id"],
        [
            "cases.business_case.environment_id",
            "cases.business_case.organization_id",
            "cases.business_case.case_id",
        ],
    )


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("cases"))
    op.create_table(
        "business_case",
        *identity_columns("case_id"),
        sa.Column("case_type", sa.String(64), nullable=False),
        sa.Column("business_key", sa.String(512), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("priority", sa.String(32), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("authority", sa.String(24), nullable=False),
        sa.Column("source_system_id", sa.Uuid()),
        sa.Column("external_case_id", sa.String(256)),
        sa.Column("business_state", JSONB(), nullable=False),
        sa.Column("completion_rule_id", sa.Uuid(), nullable=False),
        sa.Column("rule_version", sa.BigInteger(), nullable=False),
        sa.Column("source_refs", JSONB(), nullable=False),
        sa.Column("acceptance_ref", sa.Uuid()),
        sa.Column("reopened_from_version", sa.BigInteger()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "case_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "case_type", "business_key"),
        sa.ForeignKeyConstraint(
            ["environment_id", "owner_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("version>0 AND rule_version>0", name="case_versions"),
        sa.CheckConstraint("updated_at>=created_at", name="case_times"),
        sa.CheckConstraint(
            "length(trim(title))>0 AND length(trim(business_key))>0 AND length(purpose)>0",
            name="case_identity_text",
        ),
        sa.CheckConstraint(
            "(authority='SOURCE_SYSTEM' AND source_system_id IS NOT NULL "
            "AND external_case_id IS NOT NULL) OR "
            "(authority='PLATFORM_CASE' AND source_system_id IS NULL AND external_case_id IS NULL)",
            name="case_authority",
        ),
        sa.CheckConstraint(
            "status IN ('AwaitingAssignment','AwaitingReceipt','InProgress','AwaitingHandoff',"
            "'WaitingExternal','AwaitingAcceptance','Completed','Cancelled','Reopened')",
            name="case_status",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(business_state)='object' AND business_state ? 'authority' AND "
            "business_state->>'authority'=authority AND "
            "governance.valid_audit_evidence(source_refs)",
            name="case_evidence",
        ),
        sa.CheckConstraint(
            "reopened_from_version IS NULL OR "
            "(reopened_from_version>0 AND reopened_from_version<version)",
            name="case_reopened_version",
        ),
        schema="cases",
    )
    op.create_table(
        "work_item",
        *identity_columns("work_item_id"),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("result_ref", sa.String(4000)),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("receipt_ref", sa.Uuid()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "work_item_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "case_id", "work_item_id"),
        case_reference(),
        sa.ForeignKeyConstraint(
            ["environment_id", "owner_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("version>0 AND updated_at>=created_at", name="work_item_versions"),
        sa.CheckConstraint("length(trim(title))>0", name="work_item_title"),
        sa.CheckConstraint(
            "status IN ('AwaitingAssignment','AwaitingReceipt','InProgress','AwaitingHandoff',"
            "'WaitingExternal','AwaitingAcceptance','Completed','Cancelled','Reopened')",
            name="work_item_status",
        ),
        sa.CheckConstraint(
            "status<>'Completed' OR (receipt_ref IS NOT NULL AND result_ref IS NOT NULL "
            "AND length(trim(result_ref))>0)",
            name="work_item_completion_evidence",
        ),
        schema="cases",
    )
    op.create_table(
        "handoff",
        *identity_columns("handoff_id"),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("work_item_id", sa.Uuid()),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_role", sa.String(128), nullable=False),
        sa.Column("scope_ref", sa.Uuid(), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(2000), nullable=False),
        sa.Column("result_refs", JSONB(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("decision_ref", sa.Uuid()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "handoff_id"),
        case_reference(),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "case_id", "work_item_id"],
            [
                "cases.work_item.environment_id",
                "cases.work_item.organization_id",
                "cases.work_item.case_id",
                "cases.work_item.work_item_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "sender_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "receiver_id"],
            ["identity.principal.environment_id", "identity.principal.principal_id"],
        ),
        sa.CheckConstraint("version>0 AND updated_at>=created_at", name="handoff_versions"),
        sa.CheckConstraint(
            "status IN ('AwaitingReceipt','Accepted','Returned','Expired','Cancelled')",
            name="handoff_status",
        ),
        sa.CheckConstraint(
            "length(trim(receiver_role))>0 AND length(trim(reason))>0 AND "
            "governance.valid_audit_evidence(result_refs)",
            name="handoff_evidence",
        ),
        sa.CheckConstraint(
            "(status='Accepted' AND received_at IS NOT NULL AND decision_ref IS NOT NULL) OR "
            "(status='Returned' AND received_at IS NULL AND decision_ref IS NOT NULL) OR "
            "(status IN ('AwaitingReceipt','Expired','Cancelled') "
            "AND received_at IS NULL AND decision_ref IS NULL)",
            name="handoff_receipt",
        ),
        schema="cases",
    )
    op.create_table(
        "case_run",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "case_id", "run_id"),
        case_reference(),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        schema="cases",
    )
    op.create_table(
        "work_dependency",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("work_item_id", sa.Uuid(), nullable=False),
        sa.Column("predecessor_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "case_id", "work_item_id", "predecessor_id"
        ),
        case_reference(),
        sa.CheckConstraint("work_item_id<>predecessor_id", name="dependency_distinct_items"),
        schema="cases",
    )
    for column in ("work_item_id", "predecessor_id"):
        op.create_foreign_key(
            "dependency_" + column,
            "work_dependency",
            "work_item",
            ["environment_id", "organization_id", "case_id", column],
            ["environment_id", "organization_id", "case_id", "work_item_id"],
            source_schema="cases",
            referent_schema="cases",
        )
    op.create_table(
        "resource_revision",
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("resource_kind", sa.String(24), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id", "organization_id", "resource_kind", "resource_id", "version"
        ),
        case_reference(),
        sa.CheckConstraint(
            "resource_kind IN ('case','work_item','handoff') AND version>0",
            name="revision_identity",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload)='object' AND "
            "payload ?& ARRAY['environment_id','organization_id','version'] AND "
            "payload->>'environment_id'=environment_id::text "
            "AND payload->>'organization_id'=organization_id::text "
            "AND payload->>'version'=version::text",
            name="revision_scope",
        ),
        schema="cases",
    )
    op.create_table(
        "command",
        *identity_columns("command_id"),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("executor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "command_id"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "executor_id", "operation", "idempotency_key"
        ),
        case_reference(),
        sa.CheckConstraint(
            "parameter_hash ~ '^[a-f0-9]{64}$' AND result_version>0", name="command_result"
        ),
        sa.CheckConstraint(
            "length(trim(idempotency_key))>0 AND jsonb_typeof(response)='object'",
            name="command_payload",
        ),
        schema="cases",
    )
    op.create_table(
        "business_event",
        *identity_columns("event_id"),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("source_ref", sa.String(4000), nullable=False),
        sa.Column("source_event_key", sa.String(512), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("case_version", sa.BigInteger(), nullable=False),
        sa.Column("evidence_refs", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "event_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "source_ref", "source_event_key"),
        case_reference(),
        sa.CheckConstraint(
            "case_version>0 AND governance.valid_audit_evidence(evidence_refs)",
            name="business_event_evidence",
        ),
        schema="cases",
    )
    op.create_table(
        "notification_outbox",
        *identity_columns("notification_id"),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("delivery_run_id", sa.Uuid()),
        sa.Column("delivery_ref", sa.String(4000)),
        sa.Column("receipt_ref", sa.String(4000)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "notification_id"),
        sa.UniqueConstraint("environment_id", "organization_id", "event_id", "recipient_id"),
        case_reference(),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "event_id"],
            [
                "cases.business_event.environment_id",
                "cases.business_event.organization_id",
                "cases.business_event.event_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "delivery_run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.CheckConstraint(
            "status IN ('Pending','Delivered','Received','Failed','Unknown','Cancelled')",
            name="notification_status",
        ),
        sa.CheckConstraint(
            "status<>'Delivered' OR delivery_ref IS NOT NULL", name="notification_delivery"
        ),
        sa.CheckConstraint(
            "status<>'Received' OR (delivery_ref IS NOT NULL AND receipt_ref IS NOT NULL)",
            name="notification_receipt",
        ),
        schema="cases",
    )
    predicate = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE cases.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE cases.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY case_scope ON cases.{name} USING ({predicate}) "
                f"WITH CHECK ({predicate})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION cases.reject_history_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION '事项历史依据不能修改或删除'; END $$"
        )
    )
    for name in ("case_run", "resource_revision", "command", "business_event"):
        op.execute(
            sa.text(
                f"CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON cases.{name} "
                "FOR EACH ROW EXECUTE FUNCTION cases.reject_history_mutation()"
            )
        )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="cases")
    op.execute(sa.text("DROP FUNCTION cases.reject_history_mutation()"))
    op.execute(sa.schema.DropSchema("cases"))
