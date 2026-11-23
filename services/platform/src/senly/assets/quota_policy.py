from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import available_timezones

from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    AccessQuotaPolicyDefinition,
    GrantRequestDefinition,
    GrantResourceKind,
    QuotaBudgetState,
)
from senly.contracts.catalog_models import AssetContentView
from senly.contracts.metering_models import BudgetScopeState, BudgetScopeView
from senly.identity.models import TrustedExecutionContext

from .errors import AssetFailure

if TYPE_CHECKING:
    from .revisions import AssetAuthority, AssetService

type BudgetReader = Callable[[Connection, TrustedExecutionContext, UUID], BudgetScopeView]


@dataclass(frozen=True)
class AccessQuotaPolicySnapshot:
    asset_revision_id: UUID
    revision: str
    checksum: str
    definition: AccessQuotaPolicyDefinition
    budget: BudgetScopeView | None


def validate_access_quota_content(source: AssetContentView) -> None:
    definition = AccessQuotaPolicyDefinition.model_validate(source.content)
    if definition.valid_from >= definition.expires_at:
        raise AssetFailure(422, "QUOTA_PERIOD_INVALID", "额度政策的有效区间无效")
    if int(definition.requests_per_minute) > 9223372036854775807:
        raise AssetFailure(422, "QUOTA_REQUEST_LIMIT_INVALID", "每分钟请求额度超过bigint范围")
    daily = definition.daily_budget
    if daily.state == QuotaBudgetState.Known:
        if (
            daily.limit_amount is None
            or daily.currency is None
            or daily.budget_scope_id is None
            or daily.timezone is None
            or daily.timezone not in available_timezones()
        ):
            raise AssetFailure(
                422, "QUOTA_BUDGET_INVALID", "已知每日预算需要金额、币种、预算范围和时区"
            )
    elif (
        daily.limit_amount is not None
        or daily.currency is not None
        or daily.budget_scope_id is not None
        or daily.timezone is not None
        or daily.reason_ref is None
    ):
        raise AssetFailure(422, "QUOTA_BUDGET_INVALID", "未知或不适用的每日预算需要空值及对应依据")
    if (
        definition.resource_kind == GrantResourceKind.MODEL
        and daily.state == QuotaBudgetState.NotApplicable
    ):
        raise AssetFailure(422, "QUOTA_MODEL_BUDGET_REQUIRED", "模型调用需要已批准预算范围")


def read_access_quota_policy_in_transaction(
    connection: Connection,
    assets: AssetService,
    context: TrustedExecutionContext,
    request: GrantRequestDefinition,
    authorize_asset: AssetAuthority,
    budget_reader: BudgetReader,
) -> AccessQuotaPolicySnapshot:
    from .revisions import AssetService

    if not connection.in_transaction():
        raise ValueError("额度政策读取需要调用方当前事务")
    authority = authorize_asset(
        connection, context, request.quota_policy_ref, "asset_revision.read"
    )
    if (
        authority.environment_id != context.environment_id
        or authority.organization_id != context.organization_id
        or authority.initiator_id != context.initiator_id
        or authority.executor_id != context.executor_id
        or authority.purpose != context.purpose
    ):
        raise AssetFailure(
            403, "QUOTA_AUTHORITY_DENIED", "额度政策授权与当前主体、范围或用途不一致"
        )
    current_assets = AssetService(
        assets.engine, assets.schemas, authorize_asset, kind_schemas=assets.kind_schemas
    )
    published = current_assets.read_published_in_transaction(
        connection, authority, request.quota_policy_ref, "ACCESS_QUOTA_POLICY"
    )
    validate_access_quota_content(published.content)
    definition = AccessQuotaPolicyDefinition.model_validate(published.content.content)
    now = datetime.now(UTC)
    if (
        definition.resource_kind != request.resource_kind
        or definition.resource_id != request.resource_id
        or definition.resource_revision != request.resource_revision
        or definition.consumer != request.consumer
        or definition.scope_ref != request.scope_ref
        or definition.purpose != request.purpose
        or definition.purpose != context.purpose
        or not {item.root for item in request.actions}.issubset(
            {item.root for item in definition.actions}
        )
        or not definition.valid_from <= now < definition.expires_at
        or request.valid_from < definition.valid_from
        or request.expires_at > definition.expires_at
        or request.valid_from >= request.expires_at
        or request.expires_at <= now
    ):
        raise AssetFailure(
            403, "QUOTA_REQUEST_DENIED", "额度政策与当前资源、消费方、动作或有效期不一致"
        )
    daily = definition.daily_budget
    if daily.state == QuotaBudgetState.Unknown:
        raise AssetFailure(409, "QUOTA_BUDGET_UNKNOWN", "额度政策的每日预算尚未确定")
    if request.budget_scope_id != daily.budget_scope_id:
        raise AssetFailure(403, "QUOTA_BUDGET_SCOPE_DENIED", "申请预算与额度政策的预算范围不一致")
    budget = None
    if daily.state == QuotaBudgetState.Known:
        if daily.budget_scope_id is None or daily.limit_amount is None:
            raise AssetFailure(409, "QUOTA_BUDGET_UNAVAILABLE", "额度政策缺少有效预算范围或金额")
        budget = budget_reader(connection, context, daily.budget_scope_id)
        if (
            budget.environment_id != context.environment_id
            or budget.organization_id != context.organization_id
            or budget.scope_id != daily.budget_scope_id
            or budget.state != BudgetScopeState.Active
            or budget.limit_amount is None
            or budget.currency != daily.currency
            or budget.approval_ref is None
            or budget.approved_by is None
            or budget.approved_at is None
            or budget.valid_from > request.valid_from
            or budget.valid_until < request.expires_at
            or not budget.valid_from <= now < budget.valid_until
            or Decimal(daily.limit_amount) > Decimal(budget.limit_amount)
        ):
            raise AssetFailure(403, "QUOTA_BUDGET_DENIED", "每日预算缺少当前有效批准或超出预算范围")
    return AccessQuotaPolicySnapshot(
        asset_revision_id=published.revision.asset_revision_id,
        revision=published.revision.revision,
        checksum=published.content.checksum,
        definition=definition,
        budget=budget,
    )
