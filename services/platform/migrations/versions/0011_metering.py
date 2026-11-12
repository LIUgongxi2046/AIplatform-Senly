from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_metering"
down_revision = "0010_identity_membership_rows"
branch_labels = None
depends_on = None

TABLES = (
    "budget_scope",
    "budget_decision",
    "pricing",
    "run_account",
    "model_call",
    "reservation",
    "usage_record",
)
IMMUTABLE_TABLES = ("budget_decision", "pricing", "run_account", "usage_record")


def scope_columns() -> list[sa.Column[UUID]]:
    return [
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.schema.CreateSchema("metering"))
    op.create_table(
        "budget_scope",
        *scope_columns(),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("parent_scope_id", sa.Uuid()),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("limit_amount", sa.Numeric(24, 8), nullable=False),
        sa.Column("confirmed_amount", sa.Numeric(24, 8), nullable=False, server_default="0"),
        sa.Column("reserved_amount", sa.Numeric(24, 8), nullable=False, server_default="0"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approval_ref", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "scope_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "parent_scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
        ),
        sa.CheckConstraint(
            "limit_amount>=0 AND confirmed_amount>=0 AND reserved_amount>=0 AND version>0",
            name="budget_amounts",
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="budget_currency"),
        sa.CheckConstraint("valid_until>valid_from", name="budget_period"),
        sa.CheckConstraint("parent_scope_id<>scope_id", name="budget_parent"),
        schema="metering",
    )
    op.create_table(
        "budget_decision",
        *scope_columns(),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("decision_ref", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("limit_amount", sa.Numeric(24, 8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "scope_id", "version"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
        ),
        sa.CheckConstraint("version>0 AND limit_amount>=0", name="budget_decision_values"),
        sa.CheckConstraint("length(reason)>0", name="budget_decision_reason"),
        schema="metering",
    )
    op.create_table(
        "pricing",
        *scope_columns(),
        sa.Column("pricing_version", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("definition", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "pricing_version"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="pricing_currency"),
        sa.CheckConstraint("jsonb_typeof(definition)='object'", name="pricing_definition"),
        schema="metering",
    )
    op.create_table(
        "run_account",
        *scope_columns(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("root_run_id", sa.Uuid(), nullable=False),
        sa.Column("budget_scope_id", sa.Uuid(), nullable=False),
        sa.Column("organization_snapshot_ref", sa.Uuid(), nullable=False),
        sa.Column("attribution", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "run_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "root_run_id"],
            ["runtime.run.environment_id", "runtime.run.organization_id", "runtime.run.run_id"],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "budget_scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
        ),
        sa.CheckConstraint("jsonb_typeof(attribution)='object'", name="account_attribution"),
        schema="metering",
    )
    op.create_table(
        "model_call",
        *scope_columns(),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("invocation_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("original_call_id", sa.Uuid()),
        sa.Column("initiator_id", sa.Uuid(), nullable=False),
        sa.Column("executor_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("model_revision", sa.BigInteger(), nullable=False),
        sa.Column("model_version", sa.String(200), nullable=False),
        sa.Column("pricing_version", sa.Uuid(), nullable=False),
        sa.Column("trace_id", sa.Uuid(), nullable=False),
        sa.Column("span_id", sa.Uuid(), nullable=False),
        sa.Column("configuration", JSONB(), nullable=False),
        sa.Column("provider_request_id", sa.String(256)),
        sa.Column("send_state", sa.String(24), nullable=False),
        sa.Column("usage_state", sa.String(24), nullable=False),
        sa.Column("input_units", sa.Numeric(24, 8)),
        sa.Column("output_units", sa.Numeric(24, 8)),
        sa.Column("native_unit", sa.String(32), nullable=False),
        sa.Column("actual_amount", sa.Numeric(24, 8)),
        sa.Column("currency", sa.CHAR(3), nullable=False),
        sa.Column("raw_usage_ref", sa.Uuid()),
        sa.Column("usage_version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("sending_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "call_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "run_id",
            "step_id",
            "invocation_key",
            name="model_call_invocation",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id", "step_id"],
            [
                "runtime.step.environment_id",
                "runtime.step.organization_id",
                "runtime.step.run_id",
                "runtime.step.step_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "run_id"],
            [
                "metering.run_account.environment_id",
                "metering.run_account.organization_id",
                "metering.run_account.run_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "pricing_version"],
            [
                "metering.pricing.environment_id",
                "metering.pricing.organization_id",
                "metering.pricing.pricing_version",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "original_call_id"],
            [
                "metering.model_call.environment_id",
                "metering.model_call.organization_id",
                "metering.model_call.call_id",
            ],
        ),
        sa.CheckConstraint(
            "send_state IN ('Prepared','Sending','Sent','NotSent','SendUnknown')",
            name="model_call_send_state",
        ),
        sa.CheckConstraint(
            "usage_state IN ('Pending','Known','Unknown','Reconciled')",
            name="model_call_usage_state",
        ),
        sa.CheckConstraint(
            "model_revision>0 AND usage_version>=0 AND version>0", name="model_call_versions"
        ),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="model_call_digest"),
        sa.CheckConstraint("length(invocation_key)>0", name="model_call_invocation_text"),
        sa.CheckConstraint(
            "(input_units IS NULL OR input_units>=0) AND "
            "(output_units IS NULL OR output_units>=0) AND "
            "(actual_amount IS NULL OR actual_amount>=0)",
            name="model_call_amounts",
        ),
        schema="metering",
    )
    op.create_index(
        "model_call_owner",
        "model_call",
        ["environment_id", "organization_id", "initiator_id", "created_at", "call_id"],
        schema="metering",
    )
    op.create_table(
        "reservation",
        *scope_columns(),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(24, 8), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "call_id", "scope_id"),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "call_id"],
            [
                "metering.model_call.environment_id",
                "metering.model_call.organization_id",
                "metering.model_call.call_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "scope_id"],
            [
                "metering.budget_scope.environment_id",
                "metering.budget_scope.organization_id",
                "metering.budget_scope.scope_id",
            ],
        ),
        sa.CheckConstraint("amount>=0 AND version>0", name="reservation_amount"),
        sa.CheckConstraint("status IN ('Open','Settled','Released')", name="reservation_status"),
        schema="metering",
    )
    op.create_table(
        "usage_record",
        *scope_columns(),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.String(256), nullable=False),
        sa.Column("correction_version", sa.BigInteger(), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("evidence_ref", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "record_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "call_id",
            "source_key",
            name="usage_original_source",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "call_id",
            "correction_version",
            name="usage_correction_version",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "call_id"],
            [
                "metering.model_call.environment_id",
                "metering.model_call.organization_id",
                "metering.model_call.call_id",
            ],
        ),
        sa.CheckConstraint("correction_version>0", name="usage_positive_version"),
        sa.CheckConstraint("kind IN ('USAGE','BILL','DECISION')", name="usage_kind"),
        sa.CheckConstraint("request_hash ~ '^[a-f0-9]{64}$'", name="usage_digest"),
        sa.CheckConstraint(
            "length(source_key)>0 AND length(reason)>0 AND jsonb_typeof(document)='object'",
            name="usage_content",
        ),
        schema="metering",
    )
    scope = (
        "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
        "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
    )
    for name in TABLES:
        op.execute(sa.text(f"ALTER TABLE metering.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE metering.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY metering_scope ON metering.{name} "
                f"USING ({scope}) WITH CHECK ({scope})"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION metering.reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION 'Immutable metering evidence'; END $$"
        )
    )
    for name in IMMUTABLE_TABLES:
        op.execute(
            sa.text(
                f"CREATE TRIGGER immutable_evidence BEFORE UPDATE OR DELETE ON metering.{name} "
                "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
            )
        )
    op.execute(
        sa.text(
            "CREATE FUNCTION metering.protect_budget_identity() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF (NEW.environment_id,NEW.organization_id,NEW.scope_id,"
            "NEW.parent_scope_id,"
            "NEW.currency,NEW.valid_from,NEW.valid_until) IS DISTINCT FROM "
            "(OLD.environment_id,OLD.organization_id,OLD.scope_id,OLD.parent_scope_id,"
            "OLD.currency,OLD.valid_from,OLD.valid_until) THEN "
            "RAISE EXCEPTION 'Immutable budget identity'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER budget_identity BEFORE UPDATE ON metering.budget_scope "
            "FOR EACH ROW EXECUTE FUNCTION metering.protect_budget_identity()"
        )
    )


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name, schema="metering")
    op.execute(sa.text("DROP FUNCTION metering.reject_mutation()"))
    op.execute(sa.text("DROP FUNCTION metering.protect_budget_identity()"))
    op.execute(sa.schema.DropSchema("metering"))
