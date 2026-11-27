from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.membership import store
from senly.membership.models import (
    CAMPAIGN_STATUS_LABELS,
    CampaignContentInput,
    CampaignCopyDraftView,
    CampaignCreateInput,
    CampaignGenerateCopyInput,
    CampaignPage,
    CampaignReviewInput,
    CampaignSegmentInput,
    CampaignStatus,
    CampaignView,
    ConsentRevokeInput,
    MemberConsentView,
    MembershipFailureCode,
    OutreachCreateInput,
    OutreachState,
    OutreachView,
    RecipientReceiptView,
)

CopyGenerator = Callable[[TrustedExecutionContext, CampaignView, str], dict[str, Any]]


class MembershipFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class MembershipService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Callable[[UUID], str | None] | None = None,
        copy_generator: CopyGenerator | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.copy_generator = copy_generator

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise MembershipFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise MembershipFailure(
                403, MembershipFailureCode.DENIED.value, "当前请求超出授权动作"
            )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: list[str],
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise MembershipFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                command_id=str(store.new_id()),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _name(self, context: TrustedExecutionContext) -> str:
        if self.principal_name is not None:
            name = self.principal_name(context.executor_id)
            if name is not None and name.strip():
                return name
        return str(context.executor_id)

    def _campaign_row(
        self, connection: Connection, scope: dict[str, str], campaign_id: str, *, lock: bool
    ) -> RowMapping:
        stmt = select(store.campaign).where(
            store.campaign.c.environment_id == scope["environment"],
            store.campaign.c.organization_id == scope["organization"],
            store.campaign.c.campaign_id == campaign_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = connection.execute(stmt).mappings().one_or_none()
        if row is None:
            raise MembershipFailure(
                404, MembershipFailureCode.UNAVAILABLE.value, "当前范围没有对应会员活动"
            )
        return row

    def _outreach_view(self, row: RowMapping) -> OutreachView:
        receipts = [
            RecipientReceiptView.model_validate(dict(item)) for item in row["recipient_receipts"]
        ]
        raw_source = row["source_receipt"]
        source_receipt = (
            {str(k): str(v) for k, v in dict(raw_source).items()}
            if raw_source is not None
            else None
        )
        return OutreachView(
            request_id=str(row["request_id"]),
            campaign_id=str(row["campaign_id"]),
            crm_application_number=str(row["crm_application_number"]),
            content_version=str(row["content_version"]),
            channel=str(row["channel"]),
            intended_count=int(row["intended_count"]),
            sent_count=int(row["sent_count"]),
            excluded_count=int(row["excluded_count"]),
            failed_count=int(row["failed_count"]),
            unknown_count=int(row["unknown_count"]),
            state=str(row["state"]),
            recipient_receipts=receipts,
            source_receipt=source_receipt,
            created_at=store.utc(row["created_at"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def _campaign_view(
        self, connection: Connection, scope: dict[str, str], row: RowMapping
    ) -> CampaignView:
        latest_row = (
            connection.execute(
                select(store.outreach_request)
                .where(
                    store.outreach_request.c.environment_id == scope["environment"],
                    store.outreach_request.c.organization_id == scope["organization"],
                    store.outreach_request.c.campaign_id == row["campaign_id"],
                )
                .order_by(store.outreach_request.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        status = CampaignStatus(str(row["status"]))
        return CampaignView(
            campaign_id=str(row["campaign_id"]),
            campaign_code=str(row["campaign_code"]),
            title=str(row["title"]),
            purpose=str(row["purpose"]),
            crm_grant_ref=str(row["crm_grant_ref"]),
            segment_condition=str(row["segment_condition"]),
            target_region=str(row["target_region"]),
            channel=str(row["channel"]),
            unsubscribe_rule=str(row["unsubscribe_rule"]),
            scope_as_of=store.utc(row["scope_as_of"]),
            reachable_count=int(row["reachable_count"]),
            excluded_count=int(row["excluded_count"]),
            planned_date=str(row["planned_date"]),
            content_version=str(row["content_version"]),
            draft_content=str(row["draft_content"]),
            reviewer_name=row["reviewer_name"],
            review_decision=row["review_decision"],
            review_basis=row["review_basis"],
            approved_content_version=row["approved_content_version"],
            status=status.value,
            status_label=CAMPAIGN_STATUS_LABELS[status],
            latest_outreach=self._outreach_view(latest_row) if latest_row is not None else None,
            version=int(row["version"]),
            created_at=store.utc(row["created_at"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def _evaluate_segment(
        self,
        connection: Connection,
        scope: dict[str, str],
        *,
        target_region: str,
        channel: str,
    ) -> tuple[list[RowMapping], list[RowMapping]]:
        members = (
            connection.execute(
                select(store.member_consent)
                .where(
                    store.member_consent.c.environment_id == scope["environment"],
                    store.member_consent.c.organization_id == scope["organization"],
                )
                .order_by(store.member_consent.c.member_id)
            )
            .mappings()
            .all()
        )
        reachable: list[RowMapping] = []
        excluded: list[RowMapping] = []
        for member in members:
            region_match = (
                target_region in {"全部区域", "全国"} or str(member["region"]) == target_region
            )
            if not region_match:
                continue
            channel_ok = (
                bool(member["channel_wecom"])
                if channel == "企业微信"
                else bool(member["channel_sms"])
            )
            if bool(member["consent_active"]) and not bool(member["unsubscribed"]) and channel_ok:
                reachable.append(member)
            else:
                excluded.append(member)
        return reachable, excluded

    def list_campaigns(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> CampaignPage:
        self._require_action(context, "membership.campaign.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            stmt = select(store.campaign).where(
                store.campaign.c.environment_id == scope["environment"],
                store.campaign.c.organization_id == scope["organization"],
            )
            if status:
                stmt = stmt.where(store.campaign.c.status == status)
            if query:
                pattern = f"%{query}%"
                stmt = stmt.where(
                    store.campaign.c.title.ilike(pattern)
                    | store.campaign.c.campaign_code.ilike(pattern)
                    | store.campaign.c.purpose.ilike(pattern)
                )
            total = len(connection.execute(stmt).mappings().all())
            rows = (
                connection.execute(
                    stmt.order_by(store.campaign.c.campaign_code).offset(offset).limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._campaign_view(connection, scope, row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return CampaignPage(items=items, next_cursor=next_cursor, total=total)

    def get_campaign(self, context: TrustedExecutionContext, campaign_id: str) -> CampaignView:
        self._require_action(context, "membership.campaign.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._campaign_row(connection, scope, campaign_id, lock=False)
            return self._campaign_view(connection, scope, row)

    def create_campaign(
        self, context: TrustedExecutionContext, body: CampaignCreateInput, key: str
    ) -> CampaignView:
        self._require_action(context, "membership.campaign.write")
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_campaign", key, digest)
            if replay is not None:
                return CampaignView.model_validate(replay)
            reachable, excluded = self._evaluate_segment(
                connection, scope, target_region=body.target_region, channel=body.channel
            )
            campaign_id = str(store.new_id())
            count = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.campaign)
                    .where(
                        store.campaign.c.environment_id == scope["environment"],
                        store.campaign.c.organization_id == scope["organization"],
                    )
                ).scalar_one()
            )
            campaign_code = f"CMP-{now:%y%m}-{count + 1:04d}"
            connection.execute(
                store.campaign.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    campaign_id=campaign_id,
                    campaign_code=campaign_code,
                    title=body.title,
                    purpose=body.purpose,
                    crm_grant_ref=body.crm_grant_ref,
                    segment_condition=body.segment_condition,
                    target_region=body.target_region,
                    channel=body.channel,
                    unsubscribe_rule=body.unsubscribe_rule,
                    scope_as_of=now,
                    reachable_count=len(reachable),
                    excluded_count=len(excluded),
                    planned_date=body.planned_date,
                    content_version="v1.0",
                    draft_content=body.draft_content,
                    status=CampaignStatus.PENDING_REVIEW.value,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(campaign_id),
                event_type="membership.campaign.created",
                object_ref=f"membership.campaign:{campaign_id}",
                object_version=1,
                evidence=[body.crm_grant_ref, body.purpose],
            )
            view = self._campaign_view(
                connection, scope, self._campaign_row(connection, scope, campaign_id, lock=True)
            )
            self._remember(
                connection,
                context,
                operation="create_campaign",
                key=key,
                digest=digest,
                resource_id=campaign_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def calculate_segment(
        self,
        context: TrustedExecutionContext,
        campaign_id: str,
        body: CampaignSegmentInput,
        key: str,
    ) -> CampaignView:
        self._require_action(context, "membership.campaign.write")
        digest = parameter_digest({"campaign_id": campaign_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "calculate_segment", key, digest)
            if replay is not None:
                return CampaignView.model_validate(replay)
            row = self._campaign_row(connection, scope, campaign_id, lock=True)
            reachable, excluded = self._evaluate_segment(
                connection, scope, target_region=body.target_region, channel=body.channel
            )
            version = int(row["version"]) + 1
            connection.execute(
                store.campaign.update()
                .where(
                    store.campaign.c.environment_id == scope["environment"],
                    store.campaign.c.organization_id == scope["organization"],
                    store.campaign.c.campaign_id == campaign_id,
                )
                .values(
                    segment_condition=body.segment_condition,
                    target_region=body.target_region,
                    channel=body.channel,
                    unsubscribe_rule=body.unsubscribe_rule,
                    scope_as_of=now,
                    reachable_count=len(reachable),
                    excluded_count=len(excluded),
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(campaign_id),
                event_type="membership.segment.calculated",
                object_ref=f"membership.campaign:{campaign_id}",
                object_version=version,
                evidence=[body.target_region, body.channel],
            )
            view = self._campaign_view(
                connection, scope, self._campaign_row(connection, scope, campaign_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="calculate_segment",
                key=key,
                digest=digest,
                resource_id=campaign_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def save_content(
        self,
        context: TrustedExecutionContext,
        campaign_id: str,
        body: CampaignContentInput,
        key: str,
    ) -> CampaignView:
        self._require_action(context, "membership.campaign.write")
        digest = parameter_digest({"campaign_id": campaign_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "save_content", key, digest)
            if replay is not None:
                return CampaignView.model_validate(replay)
            row = self._campaign_row(connection, scope, campaign_id, lock=True)
            version = int(row["version"]) + 1
            # 修改已审核内容必须重新进入待审核，草稿/修改版不可直接触达
            connection.execute(
                store.campaign.update()
                .where(
                    store.campaign.c.environment_id == scope["environment"],
                    store.campaign.c.organization_id == scope["organization"],
                    store.campaign.c.campaign_id == campaign_id,
                )
                .values(
                    draft_content=body.draft_content,
                    content_version=body.content_version,
                    approved_content_version=None,
                    status=CampaignStatus.PENDING_REVIEW.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(campaign_id),
                event_type="membership.content.saved",
                object_ref=f"membership.campaign:{campaign_id}",
                object_version=version,
                evidence=[body.content_version],
            )
            view = self._campaign_view(
                connection, scope, self._campaign_row(connection, scope, campaign_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="save_content",
                key=key,
                digest=digest,
                resource_id=campaign_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def generate_copy(
        self,
        context: TrustedExecutionContext,
        campaign_id: str,
        body: CampaignGenerateCopyInput,
    ) -> CampaignCopyDraftView:
        self._require_action(context, "membership.campaign.write")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._campaign_row(connection, scope, campaign_id, lock=False)
            campaign = self._campaign_view(connection, scope, row)
        if self.copy_generator is None:
            raise MembershipFailure(
                503,
                MembershipFailureCode.MODEL_UNAVAILABLE.value,
                "真实大模型通道未就绪，无法生成会员运营文案草稿",
            )
        generated = self.copy_generator(context, campaign, body.instruction)
        return CampaignCopyDraftView(
            campaign_id=campaign_id,
            draft_content=str(generated["draft_content"]),
            basis=str(generated["basis"]),
            model_run_id=(
                str(generated["model_run_id"])
                if generated.get("model_run_id") is not None
                else None
            ),
            model_call_id=(
                str(generated["model_call_id"])
                if generated.get("model_call_id") is not None
                else None
            ),
            model_version=(
                str(generated["model_version"])
                if generated.get("model_version") is not None
                else None
            ),
        )

    def review_campaign(
        self,
        context: TrustedExecutionContext,
        campaign_id: str,
        body: CampaignReviewInput,
        key: str,
    ) -> CampaignView:
        self._require_action(context, "membership.campaign.review")
        if body.decision == "确认当前记录" and not body.verified:
            raise MembershipFailure(
                422,
                MembershipFailureCode.INVALID.value,
                "确认批准前必须勾选已核对当前对象、资料版本与授权范围",
            )
        digest = parameter_digest({"campaign_id": campaign_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "review_campaign", key, digest)
            if replay is not None:
                return CampaignView.model_validate(replay)
            row = self._campaign_row(connection, scope, campaign_id, lock=True)
            version = int(row["version"]) + 1
            if body.decision == "确认当前记录":
                next_status = CampaignStatus.APPROVED
                approved_version = str(row["content_version"])
                outcome = Outcome.Succeeded
            elif body.decision == "退回补充材料":
                next_status = CampaignStatus.RETURNED
                approved_version = None
                outcome = Outcome.Rejected
            else:
                next_status = CampaignStatus.DEFERRED
                approved_version = None
                outcome = Outcome.Rejected
            connection.execute(
                store.campaign.update()
                .where(
                    store.campaign.c.environment_id == scope["environment"],
                    store.campaign.c.organization_id == scope["organization"],
                    store.campaign.c.campaign_id == campaign_id,
                )
                .values(
                    reviewer_name=self._name(context),
                    review_decision=body.decision,
                    review_basis=body.basis,
                    approved_content_version=approved_version,
                    status=next_status.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(campaign_id),
                event_type="membership.campaign.reviewed",
                object_ref=f"membership.campaign:{campaign_id}",
                object_version=version,
                evidence=[body.decision, body.basis],
                outcome=outcome,
            )
            view = self._campaign_view(
                connection, scope, self._campaign_row(connection, scope, campaign_id, lock=False)
            )
            self._remember(
                connection,
                context,
                operation="review_campaign",
                key=key,
                digest=digest,
                resource_id=campaign_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def create_outreach(
        self,
        context: TrustedExecutionContext,
        campaign_id: str,
        body: OutreachCreateInput,
        key: str,
    ) -> OutreachView:
        self._require_action(context, "membership.outreach.create")
        digest = parameter_digest({"campaign_id": campaign_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_outreach", key, digest)
            if replay is not None:
                return OutreachView.model_validate(replay)
            row = self._campaign_row(connection, scope, campaign_id, lock=True)
            if (
                str(row["status"]) != CampaignStatus.APPROVED.value
                or row["approved_content_version"] != body.content_version
            ):
                raise MembershipFailure(
                    409,
                    MembershipFailureCode.CONFLICT.value,
                    "当前活动版本尚未批准或内容已变更，不能提交触达申请",
                )
            # 执行前实时复查当前授权与退订状态
            members = (
                connection.execute(
                    select(store.member_consent)
                    .where(
                        store.member_consent.c.environment_id == scope["environment"],
                        store.member_consent.c.organization_id == scope["organization"],
                    )
                    .order_by(store.member_consent.c.member_id)
                )
                .mappings()
                .all()
            )
            target_region = str(row["target_region"])
            channel = str(row["channel"])
            eligible: list[RowMapping] = []
            excluded_receipts: list[RecipientReceiptView] = []
            for member in members:
                if (
                    target_region not in {"全部区域", "全国"}
                    and str(member["region"]) != target_region
                ):
                    continue
                channel_ok = (
                    bool(member["channel_wecom"])
                    if channel == "企业微信"
                    else bool(member["channel_sms"])
                )
                if (
                    not bool(member["consent_active"])
                    or bool(member["unsubscribed"])
                    or not channel_ok
                ):
                    excluded_receipts.append(
                        RecipientReceiptView(
                            member_id=str(member["member_id"]),
                            member_name=str(member["member_name"]),
                            status="Excluded",
                            reason="执行前授权检查已排除（退订或撤权）",
                        )
                    )
                else:
                    eligible.append(member)
            if not eligible:
                raise MembershipFailure(
                    409,
                    MembershipFailureCode.CONFLICT.value,
                    "当前没有符合实时授权与退订检查的可触达会员",
                )
            sent_count = 0
            failed_count = 0
            unknown_count = 0
            receipts: list[RecipientReceiptView] = list(excluded_receipts)
            for idx, member in enumerate(eligible):
                if body.simulate_outcome == "unknown":
                    unknown_count += 1
                    receipts.append(
                        RecipientReceiptView(
                            member_id=str(member["member_id"]),
                            member_name=str(member["member_name"]),
                            status="Unknown",
                            reason="CRM 发送状态未知，仅可按原申请编号查询",
                        )
                    )
                elif body.simulate_outcome == "partial_failure" and idx == len(eligible) - 1:
                    failed_count += 1
                    receipts.append(
                        RecipientReceiptView(
                            member_id=str(member["member_id"]),
                            member_name=str(member["member_name"]),
                            status="Failed",
                            reason="SIMULATED 渠道频控拒收",
                        )
                    )
                else:
                    sent_count += 1
                    receipts.append(
                        RecipientReceiptView(
                            member_id=str(member["member_id"]),
                            member_name=str(member["member_name"]),
                            status="Delivered",
                            reason="CRM 已投递",
                        )
                    )
            if unknown_count > 0:
                outreach_state = OutreachState.UNKNOWN
                campaign_status = CampaignStatus.PARTIALLY_FAILED
            elif failed_count > 0:
                outreach_state = OutreachState.PARTIALLY_FAILED
                campaign_status = CampaignStatus.PARTIALLY_FAILED
            else:
                outreach_state = OutreachState.COMPLETED
                campaign_status = CampaignStatus.COMPLETED
            request_id = str(store.new_id())
            crm_app_no = f"CRM-{now:%y%m%d}-{int(now.timestamp()) % 100000:05d}"
            source_receipt = (
                None
                if outreach_state is OutreachState.UNKNOWN
                else {
                    "crm_application_number": crm_app_no,
                    "mode": "SIMULATED",
                    "state": outreach_state.value,
                }
            )
            connection.execute(
                store.outreach_request.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    request_id=request_id,
                    campaign_id=campaign_id,
                    crm_application_number=crm_app_no,
                    content_version=body.content_version,
                    channel=channel,
                    intended_count=len(eligible),
                    sent_count=sent_count,
                    excluded_count=len(excluded_receipts),
                    failed_count=failed_count,
                    unknown_count=unknown_count,
                    state=outreach_state.value,
                    recipient_receipts=[item.model_dump() for item in receipts],
                    source_receipt=source_receipt,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            version = int(row["version"]) + 1
            connection.execute(
                store.campaign.update()
                .where(
                    store.campaign.c.environment_id == scope["environment"],
                    store.campaign.c.organization_id == scope["organization"],
                    store.campaign.c.campaign_id == campaign_id,
                )
                .values(
                    reachable_count=len(eligible),
                    excluded_count=len(excluded_receipts),
                    status=campaign_status.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(request_id),
                event_type="membership.outreach.created",
                object_ref=f"membership.outreach:{request_id}",
                object_version=1,
                evidence=[crm_app_no, body.content_version],
            )
            created_row = (
                connection.execute(
                    select(store.outreach_request).where(
                        store.outreach_request.c.environment_id == scope["environment"],
                        store.outreach_request.c.organization_id == scope["organization"],
                        store.outreach_request.c.request_id == request_id,
                    )
                )
                .mappings()
                .one()
            )
            view = self._outreach_view(created_row)
            self._remember(
                connection,
                context,
                operation="create_outreach",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def get_outreach(self, context: TrustedExecutionContext, request_id: str) -> OutreachView:
        self._require_action(context, "membership.outreach.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.outreach_request).where(
                        store.outreach_request.c.environment_id == scope["environment"],
                        store.outreach_request.c.organization_id == scope["organization"],
                        store.outreach_request.c.request_id == request_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise MembershipFailure(
                    404, MembershipFailureCode.UNAVAILABLE.value, "当前范围没有对应触达申请"
                )
            return self._outreach_view(row)

    def query_outreach_receipt(
        self, context: TrustedExecutionContext, request_id: str, key: str
    ) -> OutreachView:
        self._require_action(context, "membership.outreach.read")
        digest = parameter_digest({"request_id": request_id})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "query_outreach_receipt", key, digest)
            if replay is not None:
                return OutreachView.model_validate(replay)
            row = (
                connection.execute(
                    select(store.outreach_request)
                    .where(
                        store.outreach_request.c.environment_id == scope["environment"],
                        store.outreach_request.c.organization_id == scope["organization"],
                        store.outreach_request.c.request_id == request_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise MembershipFailure(
                    404, MembershipFailureCode.UNAVAILABLE.value, "当前范围没有对应触达申请"
                )
            if str(row["state"]) != OutreachState.UNKNOWN.value:
                return self._outreach_view(row)
            updated_receipts: list[dict[str, Any]] = []
            delivered = 0
            for raw in row["recipient_receipts"]:
                item = dict(raw)
                if item.get("status") == "Unknown":
                    item["status"] = "Delivered"
                    item["reason"] = "按原 CRM 申请编号查得已送达回执"
                    delivered += 1
                updated_receipts.append(item)
            source_receipt = {
                "crm_application_number": str(row["crm_application_number"]),
                "query_mode": "SIMULATED",
                "state": OutreachState.COMPLETED.value,
                "queried_at": now.isoformat(),
            }
            connection.execute(
                store.outreach_request.update()
                .where(
                    store.outreach_request.c.environment_id == scope["environment"],
                    store.outreach_request.c.organization_id == scope["organization"],
                    store.outreach_request.c.request_id == request_id,
                )
                .values(
                    sent_count=int(row["sent_count"]) + delivered,
                    unknown_count=0,
                    state=OutreachState.COMPLETED.value,
                    recipient_receipts=updated_receipts,
                    source_receipt=source_receipt,
                    updated_at=now,
                )
            )
            connection.execute(
                store.campaign.update()
                .where(
                    store.campaign.c.environment_id == scope["environment"],
                    store.campaign.c.organization_id == scope["organization"],
                    store.campaign.c.campaign_id == row["campaign_id"],
                )
                .values(status=CampaignStatus.COMPLETED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(request_id),
                event_type="membership.outreach.receipt_queried",
                object_ref=f"membership.outreach:{request_id}",
                object_version=2,
                evidence=[str(row["crm_application_number"])],
            )
            refreshed = (
                connection.execute(
                    select(store.outreach_request).where(
                        store.outreach_request.c.environment_id == scope["environment"],
                        store.outreach_request.c.organization_id == scope["organization"],
                        store.outreach_request.c.request_id == request_id,
                    )
                )
                .mappings()
                .one()
            )
            view = self._outreach_view(refreshed)
            self._remember(
                connection,
                context,
                operation="query_outreach_receipt",
                key=key,
                digest=digest,
                resource_id=request_id,
                version=2,
                response=view.model_dump(mode="json"),
            )
            return view

    def revoke_consent(
        self,
        context: TrustedExecutionContext,
        member_id: str,
        body: ConsentRevokeInput,
        key: str,
    ) -> MemberConsentView:
        self._require_action(context, "membership.consent.write")
        digest = parameter_digest({"member_id": member_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "revoke_consent", key, digest)
            if replay is not None:
                return MemberConsentView.model_validate(replay)
            row = (
                connection.execute(
                    select(store.member_consent)
                    .where(
                        store.member_consent.c.environment_id == scope["environment"],
                        store.member_consent.c.organization_id == scope["organization"],
                        store.member_consent.c.member_id == member_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise MembershipFailure(
                    404, MembershipFailureCode.UNAVAILABLE.value, "当前范围没有对应会员授权记录"
                )
            connection.execute(
                store.member_consent.update()
                .where(
                    store.member_consent.c.environment_id == scope["environment"],
                    store.member_consent.c.organization_id == scope["organization"],
                    store.member_consent.c.member_id == member_id,
                )
                .values(
                    consent_active=False,
                    unsubscribed=body.unsubscribed,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=context.organization_id,
                event_type="membership.consent.revoked",
                object_ref=f"membership.consent:{member_id}",
                object_version=1,
                evidence=[member_id, body.reason],
            )
            view = MemberConsentView(
                member_id=str(row["member_id"]),
                member_name=str(row["member_name"]),
                region=str(row["region"]),
                consent_active=False,
                unsubscribed=body.unsubscribed,
                updated_at=now,
            )
            self._remember(
                connection,
                context,
                operation="revoke_consent",
                key=key,
                digest=digest,
                resource_id=member_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment_id,true),"
                "set_config('senly.organization_id',:organization_id,true)"
            ),
            scope,
        )
        consent_count = int(
            connection.execute(
                select(func.count())
                .select_from(store.member_consent)
                .where(
                    store.member_consent.c.environment_id == environment,
                    store.member_consent.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if consent_count == 0:
            members = [
                ("MEM-001", "陈桂芳", "广东", 30, True, True, True, False),
                ("MEM-002", "林建国", "广东", 45, True, True, True, False),
                ("MEM-003", "黄淑芬", "广东", 60, True, True, True, False),
                ("MEM-004", "吴志强", "广东", 15, True, True, False, True),
                ("MEM-005", "周丽华", "华东", 25, True, True, True, False),
            ]
            for (
                member_id,
                name,
                region,
                active_days,
                sms_ok,
                wecom_ok,
                consent_active,
                unsubscribed,
            ) in members:
                connection.execute(
                    store.member_consent.insert().values(
                        **scope,
                        member_id=member_id,
                        member_name=name,
                        region=region,
                        active_days=active_days,
                        channel_sms=sms_ok,
                        channel_wecom=wecom_ok,
                        consent_active=consent_active,
                        unsubscribed=unsubscribed,
                        updated_at=now,
                    )
                )
        existing = int(
            connection.execute(
                select(func.count())
                .select_from(store.campaign)
                .where(
                    store.campaign.c.environment_id == environment,
                    store.campaign.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if existing > 0:
            return
        campaigns = [
            (
                "CMP-2611-0001",
                "11月会员关怀",
                "会员服务通知",
                "CAMPAIGN-11月会员关怀",
                "广东区域近 90 天活跃会员",
                "广东",
                "企业微信",
                3,
                1,
                "2026-11-10",
                "v1.2",
                (
                    "尊敬的会员，11月健康关怀服务已开启，您可前往附近门店领取季节健康咨询服务。"
                    "回复 TD 退订。"
                ),
                CampaignStatus.PENDING_REVIEW.value,
            ),
            (
                "CMP-2611-0002",
                "会员积分提醒",
                "会员积分到期提醒",
                "CAMPAIGN-会员积分提醒",
                "全部区域活跃积分会员",
                "全部区域",
                "短信",
                4,
                1,
                "2026-11-15",
                "v1.0",
                (
                    "温馨提示：您账户内有即将到期的健康积分，欢迎登录门店小程序查看兑换规则。"
                    "回复 TD 退订。"
                ),
                CampaignStatus.APPROVED.value,
            ),
            (
                "CMP-2611-0003",
                "服务满意度回访",
                "会员满意度调研",
                "CAMPAIGN-服务满意度回访",
                "广东区域近 30 天购药会员",
                "广东",
                "企业微信",
                3,
                1,
                "2026-11-20",
                "v1.0",
                "感谢您近期选择我们的药事服务，诚邀您花一分钟反馈服务体验。回复 TD 退订。",
                CampaignStatus.DRAFT.value,
            ),
        ]
        for (
            code,
            title,
            purpose,
            grant_ref,
            condition,
            region,
            channel,
            reachable_count,
            excluded_count,
            planned_date,
            content_version,
            draft_content,
            status,
        ) in campaigns:
            connection.execute(
                store.campaign.insert().values(
                    **scope,
                    campaign_id=str(store.new_id()),
                    campaign_code=code,
                    title=title,
                    purpose=purpose,
                    crm_grant_ref=grant_ref,
                    segment_condition=condition,
                    target_region=region,
                    channel=channel,
                    unsubscribe_rule="已退订及无授权会员不纳入",
                    scope_as_of=now,
                    reachable_count=reachable_count,
                    excluded_count=excluded_count,
                    planned_date=planned_date,
                    content_version=content_version,
                    draft_content=draft_content,
                    reviewer_name=(
                        "SIMULATED运营审核"
                        if status == CampaignStatus.APPROVED.value
                        else None
                    ),
                    review_decision=(
                        "确认当前记录"
                        if status == CampaignStatus.APPROVED.value
                        else None
                    ),
                    review_basis=(
                        "已核对当前授权与内容版本"
                        if status == CampaignStatus.APPROVED.value
                        else None
                    ),
                    approved_content_version=(
                        content_version
                        if status == CampaignStatus.APPROVED.value
                        else None
                    ),
                    status=status,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
