import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0138_longtail_retail_domains"
down_revision = "0137_notification_export"
branch_labels = None
depends_on = None


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def _command_table(schema: str, constraint_name: str) -> None:
    op.create_table(
        "command",
        *_scope_columns(),
        sa.Column("command_id", sa.String(36), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
            name=constraint_name,
        ),
        schema=schema,
    )


def _enable_rls(schema: str, tables: tuple[str, ...]) -> None:
    predicate = (
        "environment_id=current_setting('senly.environment_id',true) AND "
        "organization_id=current_setting('senly.organization_id',true)"
    )
    for table in tables:
        op.execute(sa.text(f"ALTER TABLE {schema}.{table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {schema}.{table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON {schema}.{table} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def upgrade() -> None:
    # 1. membership (FR21)
    op.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "membership"'))
    op.create_table(
        "member_consent",
        *_scope_columns(),
        sa.Column("member_id", sa.String(64), nullable=False),
        sa.Column("member_name", sa.String(200), nullable=False),
        sa.Column("region", sa.String(64), nullable=False),
        sa.Column("active_days", sa.Integer(), nullable=False),
        sa.Column("channel_sms", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("channel_wecom", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("consent_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("unsubscribed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "member_id", name="member_consent_identity"
        ),
        schema="membership",
    )
    op.create_table(
        "campaign",
        *_scope_columns(),
        sa.Column("campaign_id", sa.String(64), nullable=False),
        sa.Column("campaign_code", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("purpose", sa.String(200), nullable=False),
        sa.Column("crm_grant_ref", sa.String(128), nullable=False),
        sa.Column("segment_condition", sa.Text(), nullable=False),
        sa.Column("target_region", sa.String(64), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("unsubscribe_rule", sa.String(200), nullable=False),
        sa.Column("scope_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reachable_count", sa.Integer(), nullable=False),
        sa.Column("excluded_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("planned_date", sa.String(32), nullable=False),
        sa.Column("content_version", sa.String(32), nullable=False),
        sa.Column("draft_content", sa.Text(), nullable=False),
        sa.Column("reviewer_name", sa.String(200)),
        sa.Column("review_decision", sa.String(32)),
        sa.Column("review_basis", sa.Text()),
        sa.Column("approved_content_version", sa.String(32)),
        sa.Column("status", sa.String(32), nullable=False, server_default="PendingReview"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "status IN ('Draft','PendingReview','Approved','Returned',"
            "'Deferred','PartiallyFailed','Completed')",
            name="membership_campaign_status",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "campaign_id", name="membership_campaign_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "campaign_code", name="membership_campaign_code"
        ),
        schema="membership",
    )
    op.create_index(
        "membership_campaign_scope",
        "campaign",
        ["environment_id", "organization_id", "status"],
        schema="membership",
    )
    op.create_table(
        "outreach_request",
        *_scope_columns(),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("campaign_id", sa.String(64), nullable=False),
        sa.Column("crm_application_number", sa.String(64), nullable=False),
        sa.Column("content_version", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("intended_count", sa.Integer(), nullable=False),
        sa.Column("sent_count", sa.Integer(), nullable=False),
        sa.Column("excluded_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("unknown_count", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("recipient_receipts", postgresql.JSONB(), nullable=False),
        sa.Column("source_receipt", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "state IN ('Submitted','PartiallyFailed','Unknown','Completed')",
            name="membership_outreach_state",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "request_id", name="membership_outreach_identity"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "campaign_id"],
            [
                "membership.campaign.environment_id",
                "membership.campaign.organization_id",
                "membership.campaign.campaign_id",
            ],
            name="membership_outreach_campaign_fk",
        ),
        schema="membership",
    )
    op.create_index(
        "membership_outreach_campaign",
        "outreach_request",
        ["environment_id", "organization_id", "campaign_id"],
        schema="membership",
    )
    _command_table("membership", "membership_command_idempotency")
    _enable_rls("membership", ("member_consent", "campaign", "outreach_request", "command"))

    # 2. recall (FR22)
    op.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "recall"'))
    op.create_table(
        "notice",
        *_scope_columns(),
        sa.Column("recall_id", sa.String(64), nullable=False),
        sa.Column("recall_number", sa.String(64), nullable=False),
        sa.Column("notice_version", sa.String(32), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("batch_number", sa.String(64), nullable=False),
        sa.Column("affected_store_count", sa.Integer(), nullable=False),
        sa.Column("has_trace_gap", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("trace_gap_detail", sa.Text(), nullable=False),
        sa.Column("scope_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("scope_confirmed_by", sa.String(200)),
        sa.Column("scope_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("scope_confirm_basis", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False, server_default="PendingScope"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "status IN ('PendingScope','ScopeConfirmed','Assigned',"
            "'PartiallyDisposed','Completed')",
            name="recall_notice_status",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "recall_id", name="recall_notice_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "recall_number", name="recall_notice_number"
        ),
        schema="recall",
    )
    op.create_index(
        "recall_notice_scope",
        "notice",
        ["environment_id", "organization_id", "status"],
        schema="recall",
    )
    op.create_table(
        "store_task",
        *_scope_columns(),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("recall_id", sa.String(64), nullable=False),
        sa.Column("store_id", sa.String(64), nullable=False),
        sa.Column("store_name", sa.String(200), nullable=False),
        sa.Column("assignee_id", sa.String(36), nullable=False),
        sa.Column("assignee_name", sa.String(200), nullable=False),
        sa.Column("target_qty", sa.Integer(), nullable=False),
        sa.Column("disposed_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quarantined_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("acceptance_status", sa.String(32), nullable=False, server_default="Pending"),
        sa.Column("disposal_status", sa.String(32), nullable=False, server_default="Pending"),
        sa.Column("source_disposal_ref", sa.String(64)),
        sa.Column("evidence_note", sa.Text()),
        sa.Column("deadline_at", sa.String(64), nullable=False),
        sa.Column("requirement", sa.Text(), nullable=False),
        sa.Column("case_id", sa.String(64)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "disposal_status IN ('Pending','Disposed')", name="recall_task_disposal_status"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "task_id", name="recall_store_task_identity"
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "recall_id"],
            [
                "recall.notice.environment_id",
                "recall.notice.organization_id",
                "recall.notice.recall_id",
            ],
            name="recall_store_task_notice_fk",
        ),
        schema="recall",
    )
    op.create_index(
        "recall_task_notice",
        "store_task",
        ["environment_id", "organization_id", "recall_id"],
        schema="recall",
    )
    _command_table("recall", "recall_command_idempotency")
    _enable_rls("recall", ("notice", "store_task", "command"))

    # 3. replenishment (FR23 + FR16)
    op.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "replenishment"'))
    op.create_table(
        "forecast_profile",
        *_scope_columns(),
        sa.Column("profile_id", sa.String(64), nullable=False),
        sa.Column("profile_code", sa.String(64), nullable=False),
        sa.Column("service_status", sa.String(16), nullable=False, server_default="INACTIVE"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("service_status IN ('INACTIVE')", name="forecast_profile_inactive"),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "profile_id", name="forecast_profile_identity"
        ),
        schema="replenishment",
    )
    op.create_table(
        "plan",
        *_scope_columns(),
        sa.Column("plan_id", sa.String(64), nullable=False),
        sa.Column("plan_code", sa.String(64), nullable=False),
        sa.Column("case_number", sa.String(64), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("store_id", sa.String(64), nullable=False),
        sa.Column("store_name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("unit_price_cny", sa.Numeric(12, 2), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("daily_sales", sa.Numeric(12, 2), nullable=False),
        sa.Column("current_stock", sa.Integer(), nullable=False),
        sa.Column("in_transit_stock", sa.Integer(), nullable=False),
        sa.Column("safety_stock", sa.Integer(), nullable=False),
        sa.Column("pack_size", sa.Integer(), nullable=False),
        sa.Column("min_order_qty", sa.Integer(), nullable=False),
        sa.Column("budget_limit_cny", sa.Numeric(12, 2), nullable=False),
        sa.Column("recommended_qty", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_cny", sa.Numeric(12, 2), nullable=False),
        sa.Column("constraint_feasible", sa.Boolean(), nullable=False),
        sa.Column("constraint_message", sa.Text(), nullable=False),
        sa.Column("calculation_basis", sa.Text(), nullable=False),
        sa.Column("stock_snapshot_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("baseline_version", sa.String(64), nullable=False),
        sa.Column("adjustment_reason", sa.Text()),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("adopted_approval_id", sa.String(64)),
        sa.Column("adopted_fulfillment_id", sa.String(64)),
        sa.Column("model_run_id", sa.String(64)),
        sa.Column("model_call_id", sa.String(64)),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "status IN ('Calculated','Confirmed','Infeasible','Superseded','Adopted')",
            name="replenishment_plan_status",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "plan_id", name="replenishment_plan_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "plan_code", name="replenishment_plan_code"
        ),
        schema="replenishment",
    )
    op.create_index(
        "replenishment_plan_scope",
        "plan",
        ["environment_id", "organization_id", "status"],
        schema="replenishment",
    )
    _command_table("replenishment", "replenishment_command_idempotency")
    _enable_rls("replenishment", ("forecast_profile", "plan", "command"))

    # 4. followup (FR24)
    op.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "followup"'))
    op.create_table(
        "task",
        *_scope_columns(),
        sa.Column("followup_id", sa.String(64), nullable=False),
        sa.Column("followup_number", sa.String(64), nullable=False),
        sa.Column("patient_name", sa.String(200), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("purpose", sa.String(200), nullable=False),
        sa.Column("consent_scope", sa.String(200), nullable=False),
        sa.Column("consent_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("assignee_id", sa.String(36), nullable=False),
        sa.Column("assignee_name", sa.String(200), nullable=False),
        sa.Column("source_doc_ref", sa.String(200), nullable=False),
        sa.Column("facts_summary", sa.Text(), nullable=False),
        sa.Column("pending_checks", postgresql.JSONB(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("channel", sa.String(32)),
        sa.Column("review_decision", sa.String(32)),
        sa.Column("review_basis", sa.Text()),
        sa.Column("reviewed_by", sa.String(200)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("approved_draft_version", sa.Integer()),
        sa.Column("outreach_request_id", sa.String(64)),
        sa.Column("channel_receipt_state", sa.String(24)),
        sa.Column("service_outcome", sa.String(32)),
        sa.Column("case_id", sa.String(64)),
        sa.Column("status", sa.String(32), nullable=False, server_default="PendingReview"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.CheckConstraint(
            "status IN ('PendingReview','PendingContact','ContactedPendingResult',"
            "'UnreachableReschedule','Completed','Stopped','ConsentRevoked')",
            name="followup_task_status",
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "followup_id", name="followup_task_identity"
        ),
        sa.UniqueConstraint(
            "environment_id", "organization_id", "followup_number", name="followup_task_number"
        ),
        schema="followup",
    )
    op.create_index(
        "followup_task_scope",
        "task",
        ["environment_id", "organization_id", "status"],
        schema="followup",
    )
    op.create_table(
        "event",
        *_scope_columns(),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("followup_id", sa.String(64), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "followup_id",
            "sequence",
            name="followup_event_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "followup_id"],
            [
                "followup.task.environment_id",
                "followup.task.organization_id",
                "followup.task.followup_id",
            ],
            name="followup_event_task_fk",
        ),
        schema="followup",
    )
    op.create_index(
        "followup_event_task",
        "event",
        ["environment_id", "organization_id", "followup_id"],
        schema="followup",
    )
    _command_table("followup", "followup_command_idempotency")
    _enable_rls("followup", ("task", "event", "command"))

    # 补齐 Stage 3 药事模块在运行期已使用的增量列，确保全新空库 Alembic 迁移完整一致
    op.execute(
        sa.text(
            "ALTER TABLE pharmacy.pharmacy_task "
            "ADD COLUMN IF NOT EXISTS case_id VARCHAR(64)"
        )
    )
    op.execute(
        sa.text(
            "ALTER TABLE pharmacy.pharmacy_material "
            "ADD COLUMN IF NOT EXISTS extracted_fields JSONB"
        )
    )


def downgrade() -> None:
    raise RuntimeError("零售与医药长尾业务记录不允许自动降级")
