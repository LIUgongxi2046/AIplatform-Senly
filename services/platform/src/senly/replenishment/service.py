from collections.abc import Callable
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from math import ceil
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.replenishment import store
from senly.replenishment.models import (
    PLAN_STATUS_LABELS,
    ForecastProfileView,
    PlanAdoptInput,
    PlanConfirmInput,
    PlanCreateInput,
    PlanPage,
    PlanStatus,
    PlanView,
    ReplenishmentFailureCode,
    SnapshotRefreshInput,
)

PlanAdvisor = Callable[[TrustedExecutionContext, dict[str, Any]], dict[str, Any]]
OnPlanAdopted = Callable[
    [TrustedExecutionContext, PlanView, PlanAdoptInput], tuple[str, str | None]
]
ReadPlanFulfillment = Callable[[TrustedExecutionContext, UUID], str | None]


class ReplenishmentFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _evaluate_constraints(
    *,
    qty: int,
    unit_price_cny: Decimal,
    pack_size: int,
    min_order_qty: int,
    budget_limit_cny: Decimal,
) -> tuple[Decimal, bool, str]:
    cost = (unit_price_cny * Decimal(qty)).quantize(Decimal("0.01"))
    reasons: list[str] = []
    if qty <= 0:
        reasons.append("补货数量必须大于 0")
    if qty < min_order_qty:
        reasons.append(f"低于最小起订量 {min_order_qty}")
    if qty % pack_size != 0:
        reasons.append(f"必须为包装规格 {pack_size} 的整数倍")
    if cost > budget_limit_cny:
        reasons.append(f"预估金额 ¥{cost} 超出预算上限 ¥{budget_limit_cny}")
    if reasons:
        return cost, False, "；".join(reasons)
    return cost, True, "满足包装规格、最小起订量与预算约束"


def _compute_recommended_qty(
    *,
    lead_time_days: int,
    daily_sales: Decimal,
    current_stock: int,
    in_transit_stock: int,
    safety_stock: int,
    pack_size: int,
    min_order_qty: int,
) -> int:
    demand_during_lead = (daily_sales * Decimal(lead_time_days)).to_integral_value(
        rounding=ROUND_CEILING
    )
    target = safety_stock + int(demand_during_lead)
    net_need = max(0, target - current_stock - in_transit_stock)
    base_qty = max(min_order_qty, net_need) if net_need > 0 else min_order_qty
    packs = ceil(base_qty / pack_size)
    return packs * pack_size


class ReplenishmentService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        plan_advisor: PlanAdvisor | None = None,
        on_plan_adopted: OnPlanAdopted | None = None,
        read_plan_fulfillment: ReadPlanFulfillment | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.plan_advisor = plan_advisor
        self.on_plan_adopted = on_plan_adopted
        self.read_plan_fulfillment = read_plan_fulfillment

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
            raise ReplenishmentFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise ReplenishmentFailure(
                403, ReplenishmentFailureCode.DENIED.value, "当前请求超出授权动作"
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
            raise ReplenishmentFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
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

    def _plan_row(
        self, connection: Connection, scope: dict[str, str], plan_id: str, *, lock: bool
    ) -> RowMapping:
        stmt = select(store.plan).where(
            store.plan.c.environment_id == scope["environment"],
            store.plan.c.organization_id == scope["organization"],
            store.plan.c.plan_id == plan_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = connection.execute(stmt).mappings().one_or_none()
        if row is None:
            raise ReplenishmentFailure(
                404, ReplenishmentFailureCode.UNAVAILABLE.value, "当前范围没有对应补货方案"
            )
        return row

    def _plan_view(self, row: RowMapping) -> PlanView:
        status = PlanStatus(str(row["status"]))
        return PlanView(
            plan_id=str(row["plan_id"]),
            plan_code=str(row["plan_code"]),
            case_number=str(row["case_number"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            unit=str(row["unit"]),
            unit_price_cny=str(Decimal(str(row["unit_price_cny"])).quantize(Decimal("0.01"))),
            lead_time_days=int(row["lead_time_days"]),
            daily_sales=str(Decimal(str(row["daily_sales"])).quantize(Decimal("0.01"))),
            current_stock=int(row["current_stock"]),
            in_transit_stock=int(row["in_transit_stock"]),
            safety_stock=int(row["safety_stock"]),
            pack_size=int(row["pack_size"]),
            min_order_qty=int(row["min_order_qty"]),
            budget_limit_cny=str(Decimal(str(row["budget_limit_cny"])).quantize(Decimal("0.01"))),
            recommended_qty=int(row["recommended_qty"]),
            estimated_cost_cny=str(
                Decimal(str(row["estimated_cost_cny"])).quantize(Decimal("0.01"))
            ),
            constraint_feasible=bool(row["constraint_feasible"]),
            constraint_message=str(row["constraint_message"]),
            calculation_basis=str(row["calculation_basis"]),
            stock_snapshot_version=int(row["stock_snapshot_version"]),
            baseline_version=str(row["baseline_version"]),
            adjustment_reason=row["adjustment_reason"],
            status=status.value,
            status_label=PLAN_STATUS_LABELS[status],
            adopted_approval_id=row["adopted_approval_id"],
            adopted_fulfillment_id=row["adopted_fulfillment_id"],
            model_run_id=row["model_run_id"],
            model_call_id=row["model_call_id"],
            version=int(row["version"]),
            created_at=store.utc(row["created_at"]),
            updated_at=store.utc(row["updated_at"]),
        )

    def get_forecast_profile(self, context: TrustedExecutionContext) -> ForecastProfileView:
        self._require_action(context, "replenishment.plan.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.forecast_profile).where(
                        store.forecast_profile.c.environment_id == scope["environment"],
                        store.forecast_profile.c.organization_id == scope["organization"],
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                now = datetime.now(UTC)
                return ForecastProfileView(
                    profile_id="FR16-CP10-DEFAULT",
                    profile_code="CP10-FORECAST",
                    service_status="INACTIVE",
                    reason=(
                        "FR16 独立预测服务保持 INACTIVE；"
                        "需有效范围决定、真实历史与固定基准后才可启用"
                    ),
                    updated_at=now,
                )
            return ForecastProfileView(
                profile_id=str(row["profile_id"]),
                profile_code=str(row["profile_code"]),
                service_status=str(row["service_status"]),
                reason=str(row["reason"]),
                updated_at=store.utc(row["updated_at"]),
            )

    def reject_inactive_forecast(self, context: TrustedExecutionContext) -> None:
        del context
        raise ReplenishmentFailure(
            409,
            ReplenishmentFailureCode.FORECAST_INACTIVE.value,
            "FR16 独立预测服务当前为 INACTIVE 停用状态，未获范围决定前禁止调用",
        )

    def list_plans(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> PlanPage:
        self._require_action(context, "replenishment.plan.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            stmt = select(store.plan).where(
                store.plan.c.environment_id == scope["environment"],
                store.plan.c.organization_id == scope["organization"],
            )
            if status:
                stmt = stmt.where(store.plan.c.status == status)
            if query:
                pattern = f"%{query}%"
                stmt = stmt.where(
                    store.plan.c.case_number.ilike(pattern)
                    | store.plan.c.product_name.ilike(pattern)
                    | store.plan.c.plan_code.ilike(pattern)
                )
            total = len(connection.execute(stmt).mappings().all())
            rows = (
                connection.execute(
                    stmt.order_by(store.plan.c.plan_code).offset(offset).limit(limit)
                )
                .mappings()
                .all()
            )
            items = [self._plan_view(row) for row in rows]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return PlanPage(items=items, next_cursor=next_cursor, total=total)

    def get_plan(self, context: TrustedExecutionContext, plan_id: str) -> PlanView:
        self._require_action(context, "replenishment.plan.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            view = self._plan_view(self._plan_row(connection, scope, plan_id, lock=False))
        approval_id = view.adopted_approval_id
        if (
            self.read_plan_fulfillment is not None
            and approval_id is not None
            and not approval_id.startswith("APR-")
        ):
            current = self.read_plan_fulfillment(context, UUID(approval_id))
            return view.model_copy(update={"adopted_fulfillment_id": current})
        return view

    def create_plan(
        self, context: TrustedExecutionContext, body: PlanCreateInput, key: str
    ) -> PlanView:
        self._require_action(context, "replenishment.plan.write")
        if body.use_independent_forecast_service:
            raise ReplenishmentFailure(
                409,
                ReplenishmentFailureCode.FORECAST_INACTIVE.value,
                "FR16 独立预测服务当前为 INACTIVE 停用状态，补货方案不能自动启用 CP10",
            )
        digest = parameter_digest({"body": body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "create_plan", key, digest)
            if replay is not None:
                return PlanView.model_validate(replay)
            recommended_qty = _compute_recommended_qty(
                lead_time_days=body.lead_time_days,
                daily_sales=body.daily_sales,
                current_stock=body.current_stock,
                in_transit_stock=body.in_transit_stock,
                safety_stock=body.safety_stock,
                pack_size=body.pack_size,
                min_order_qty=body.min_order_qty,
            )
            cost, feasible, constraint_msg = _evaluate_constraints(
                qty=recommended_qty,
                unit_price_cny=body.unit_price_cny,
                pack_size=body.pack_size,
                min_order_qty=body.min_order_qty,
                budget_limit_cny=body.budget_limit_cny,
            )
            basis = (
                f"依据基准 {body.baseline_version}：安全库存 {body.safety_stock}{body.unit}"
                f" + {body.lead_time_days}天交期销量（日均 {body.daily_sales}）"
                f" − 当前可用 {body.current_stock}{body.unit}"
                f" − 在途 {body.in_transit_stock}{body.unit}，"
                f"按包装 {body.pack_size} 与起订量 {body.min_order_qty} "
                f"计算建议补货 {recommended_qty}{body.unit}。"
            )
            model_run_id: str | None = None
            model_call_id: str | None = None
            if body.use_model:
                if self.plan_advisor is None:
                    raise ReplenishmentFailure(
                        503,
                        "MODEL_ADAPTER_UNAVAILABLE",
                        "真实大模型通道未就绪，无法生成补货方案解释",
                    )
                advice = self.plan_advisor(
                    context,
                    {
                        "case_number": body.case_number,
                        "product_name": body.product_name,
                        "sku": body.sku,
                        "store_name": body.store_name,
                        "recommended_qty": recommended_qty,
                        "estimated_cost_cny": str(cost),
                        "budget_limit_cny": str(body.budget_limit_cny),
                        "constraint_feasible": feasible,
                        "constraint_message": constraint_msg,
                        "base_basis": basis,
                    },
                )
                basis = str(advice["basis"])
                model_run_id = (
                    str(advice["model_run_id"]) if advice.get("model_run_id") else None
                )
                model_call_id = (
                    str(advice["model_call_id"]) if advice.get("model_call_id") else None
                )

            plan_id = str(store.new_id())
            count = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.plan)
                    .where(
                        store.plan.c.environment_id == scope["environment"],
                        store.plan.c.organization_id == scope["organization"],
                    )
                ).scalar_one()
            )
            plan_code = f"RPL-{now:%y%m}-{count + 1:04d}"
            status = PlanStatus.CALCULATED if feasible else PlanStatus.INFEASIBLE
            connection.execute(
                store.plan.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    plan_id=plan_id,
                    plan_code=plan_code,
                    case_number=body.case_number,
                    sku=body.sku,
                    product_name=body.product_name,
                    store_id=body.store_id,
                    store_name=body.store_name,
                    unit=body.unit,
                    unit_price_cny=body.unit_price_cny,
                    lead_time_days=body.lead_time_days,
                    daily_sales=body.daily_sales,
                    current_stock=body.current_stock,
                    in_transit_stock=body.in_transit_stock,
                    safety_stock=body.safety_stock,
                    pack_size=body.pack_size,
                    min_order_qty=body.min_order_qty,
                    budget_limit_cny=body.budget_limit_cny,
                    recommended_qty=recommended_qty,
                    estimated_cost_cny=cost,
                    constraint_feasible=feasible,
                    constraint_message=constraint_msg,
                    calculation_basis=basis,
                    stock_snapshot_version=1,
                    baseline_version=body.baseline_version,
                    status=status.value,
                    model_run_id=model_run_id,
                    model_call_id=model_call_id,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(plan_id),
                event_type="replenishment.plan.created",
                object_ref=f"replenishment.plan:{plan_id}",
                object_version=1,
                evidence=[plan_code, body.baseline_version],
            )
            view = self._plan_view(self._plan_row(connection, scope, plan_id, lock=True))
            self._remember(
                connection,
                context,
                operation="create_plan",
                key=key,
                digest=digest,
                resource_id=plan_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def confirm_plan(
        self,
        context: TrustedExecutionContext,
        plan_id: str,
        body: PlanConfirmInput,
        key: str,
    ) -> PlanView:
        self._require_action(context, "replenishment.plan.write")
        digest = parameter_digest({"plan_id": plan_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "confirm_plan", key, digest)
            if replay is not None:
                return PlanView.model_validate(replay)
            row = self._plan_row(connection, scope, plan_id, lock=True)
            if int(row["stock_snapshot_version"]) != body.expected_snapshot_version:
                raise ReplenishmentFailure(
                    409,
                    ReplenishmentFailureCode.SNAPSHOT_CHANGED.value,
                    "库存或交期快照已变更，请重新测算后再确认方案",
                )
            if str(row["status"]) == PlanStatus.ADOPTED.value:
                raise ReplenishmentFailure(
                    409, ReplenishmentFailureCode.CONFLICT.value, "已采纳的补货方案不能重复修改"
                )
            cost, feasible, constraint_msg = _evaluate_constraints(
                qty=body.recommended_qty,
                unit_price_cny=Decimal(str(row["unit_price_cny"])),
                pack_size=int(row["pack_size"]),
                min_order_qty=int(row["min_order_qty"]),
                budget_limit_cny=Decimal(str(row["budget_limit_cny"])),
            )
            if not feasible:
                raise ReplenishmentFailure(
                    409,
                    ReplenishmentFailureCode.INFEASIBLE.value,
                    f"调整数量不满足补货约束：{constraint_msg}",
                )
            version = int(row["version"]) + 1
            connection.execute(
                store.plan.update()
                .where(
                    store.plan.c.environment_id == scope["environment"],
                    store.plan.c.organization_id == scope["organization"],
                    store.plan.c.plan_id == plan_id,
                )
                .values(
                    recommended_qty=body.recommended_qty,
                    estimated_cost_cny=cost,
                    constraint_feasible=True,
                    constraint_message=constraint_msg,
                    adjustment_reason=body.adjustment_reason,
                    status=PlanStatus.CONFIRMED.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(plan_id),
                event_type="replenishment.plan.confirmed",
                object_ref=f"replenishment.plan:{plan_id}",
                object_version=version,
                evidence=[str(body.recommended_qty), body.adjustment_reason],
            )
            view = self._plan_view(self._plan_row(connection, scope, plan_id, lock=False))
            self._remember(
                connection,
                context,
                operation="confirm_plan",
                key=key,
                digest=digest,
                resource_id=plan_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def refresh_snapshot(
        self,
        context: TrustedExecutionContext,
        plan_id: str,
        body: SnapshotRefreshInput,
        key: str,
    ) -> PlanView:
        self._require_action(context, "replenishment.plan.write")
        digest = parameter_digest({"plan_id": plan_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "refresh_snapshot", key, digest)
            if replay is not None:
                return PlanView.model_validate(replay)
            row = self._plan_row(connection, scope, plan_id, lock=True)
            if str(row["status"]) == PlanStatus.ADOPTED.value:
                raise ReplenishmentFailure(
                    409, ReplenishmentFailureCode.CONFLICT.value, "已采纳的方案不能覆盖原快照"
                )
            new_lead_time = (
                body.lead_time_days
                if body.lead_time_days is not None
                else int(row["lead_time_days"])
            )
            new_snapshot_version = int(row["stock_snapshot_version"]) + 1
            recommended_qty = _compute_recommended_qty(
                lead_time_days=new_lead_time,
                daily_sales=Decimal(str(row["daily_sales"])),
                current_stock=body.current_stock,
                in_transit_stock=body.in_transit_stock,
                safety_stock=int(row["safety_stock"]),
                pack_size=int(row["pack_size"]),
                min_order_qty=int(row["min_order_qty"]),
            )
            cost, feasible, constraint_msg = _evaluate_constraints(
                qty=recommended_qty,
                unit_price_cny=Decimal(str(row["unit_price_cny"])),
                pack_size=int(row["pack_size"]),
                min_order_qty=int(row["min_order_qty"]),
                budget_limit_cny=Decimal(str(row["budget_limit_cny"])),
            )
            version = int(row["version"]) + 1
            connection.execute(
                store.plan.update()
                .where(
                    store.plan.c.environment_id == scope["environment"],
                    store.plan.c.organization_id == scope["organization"],
                    store.plan.c.plan_id == plan_id,
                )
                .values(
                    current_stock=body.current_stock,
                    in_transit_stock=body.in_transit_stock,
                    lead_time_days=new_lead_time,
                    recommended_qty=recommended_qty,
                    estimated_cost_cny=cost,
                    constraint_feasible=feasible,
                    constraint_message=constraint_msg,
                    stock_snapshot_version=new_snapshot_version,
                    status=PlanStatus.SUPERSEDED.value if feasible else PlanStatus.INFEASIBLE.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(plan_id),
                event_type="replenishment.snapshot.refreshed",
                object_ref=f"replenishment.plan:{plan_id}",
                object_version=version,
                evidence=[f"snapshot:v{new_snapshot_version}"],
            )
            view = self._plan_view(self._plan_row(connection, scope, plan_id, lock=False))
            self._remember(
                connection,
                context,
                operation="refresh_snapshot",
                key=key,
                digest=digest,
                resource_id=plan_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def adopt_plan(
        self,
        context: TrustedExecutionContext,
        plan_id: str,
        body: PlanAdoptInput,
        key: str,
    ) -> PlanView:
        self._require_action(context, "replenishment.plan.adopt")
        digest = parameter_digest({"plan_id": plan_id, **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._plan_row(connection, scope, plan_id, lock=True)
            replay = self._replay(connection, context, "adopt_plan", key, digest)
            if replay is not None:
                return PlanView.model_validate(replay)
            if int(row["stock_snapshot_version"]) != body.expected_snapshot_version:
                raise ReplenishmentFailure(
                    409,
                    ReplenishmentFailureCode.SNAPSHOT_CHANGED.value,
                    "库存或交期快照已经变化，阻止按旧参数提交采纳",
                )
            if (
                not bool(row["constraint_feasible"])
                or str(row["status"]) == PlanStatus.INFEASIBLE.value
            ):
                raise ReplenishmentFailure(
                    409,
                    ReplenishmentFailureCode.INFEASIBLE.value,
                    f"方案当前约束不可满足，禁止采纳：{row['constraint_message']}",
                )
            if str(row["status"]) != PlanStatus.CONFIRMED.value:
                raise ReplenishmentFailure(
                    409,
                    ReplenishmentFailureCode.CONFLICT.value,
                    "请先确认当前快照下的补货方案数量后再采纳",
                )
            if self.on_plan_adopted is None:
                raise ReplenishmentFailure(
                    503, "REPLENISHMENT_APPROVAL_UNAVAILABLE", "当前补货审批渠道不可用"
                )
            approval_id, fulfillment_id = self.on_plan_adopted(
                context, self._plan_view(row), body
            )
            version = int(row["version"]) + 1
            connection.execute(
                store.plan.update()
                .where(
                    store.plan.c.environment_id == scope["environment"],
                    store.plan.c.organization_id == scope["organization"],
                    store.plan.c.plan_id == plan_id,
                )
                .values(
                    status=PlanStatus.ADOPTED.value,
                    adopted_approval_id=approval_id,
                    adopted_fulfillment_id=fulfillment_id,
                    version=version,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(plan_id),
                event_type="replenishment.plan.adopted",
                object_ref=f"replenishment.plan:{plan_id}",
                object_version=version,
                evidence=[approval_id, body.note],
            )
            view = self._plan_view(self._plan_row(connection, scope, plan_id, lock=False))
            self._remember(
                connection,
                context,
                operation="adopt_plan",
                key=key,
                digest=digest,
                resource_id=plan_id,
                version=version,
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
        profile_count = int(
            connection.execute(
                select(func.count())
                .select_from(store.forecast_profile)
                .where(
                    store.forecast_profile.c.environment_id == environment,
                    store.forecast_profile.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if profile_count == 0:
            connection.execute(
                store.forecast_profile.insert().values(
                    **scope,
                    profile_id=str(store.new_id()),
                    profile_code="CP10-FORECAST",
                    service_status="INACTIVE",
                    reason="FR16 独立预测服务保持 INACTIVE；当前仅启用确定性规则补货计算",
                    updated_at=now,
                )
            )
        existing = int(
            connection.execute(
                select(func.count())
                .select_from(store.plan)
                .where(
                    store.plan.c.environment_id == environment,
                    store.plan.c.organization_id == organization,
                )
            ).scalar_one()
        )
        if existing > 0:
            return
        plans = [
            (
                "RPL-2611-0001",
                "INV-0248",
                "SKU-VITC-001",
                "维生素C片",
                "STORE-GZ-01",
                "广州天河中心店",
                "盒",
                Decimal("24.00"),
                2,
                Decimal("14.00"),
                12,
                0,
                40,
                1,
                10,
                Decimal("2000.00"),
                56,
                Decimal("1344.00"),
                True,
                "满足包装规格、最小起订量与预算约束",
                "按 BL-2026Q4-V1 测算：安全库存 40盒 + 2天交期销量 28盒 − 当前库存 12盒 = 56盒",
                PlanStatus.CALCULATED.value,
            ),
            (
                "RPL-2611-0002",
                "INV-0249",
                "SKU-MASK-001",
                "医用外科口罩",
                "STORE-SZ-01",
                "深圳南山店",
                "盒",
                Decimal("18.50"),
                3,
                Decimal("20.00"),
                30,
                20,
                60,
                10,
                20,
                Decimal("2500.00"),
                70,
                Decimal("1295.00"),
                True,
                "满足包装规格、最小起订量与预算约束",
                "按 BL-2026Q4-V1 测算：安全库存 60盒 + 3天交期销量 60盒 − 当前与在途 50盒 = 70盒",
                PlanStatus.CALCULATED.value,
            ),
        ]
        for (
            plan_code,
            case_number,
            sku,
            product_name,
            store_id,
            store_name,
            unit,
            unit_price,
            lead_days,
            daily_sales,
            current_stock,
            in_transit,
            safety_stock,
            pack_size,
            min_qty,
            budget_limit,
            rec_qty,
            est_cost,
            feasible,
            constraint_msg,
            basis,
            status,
        ) in plans:
            connection.execute(
                store.plan.insert().values(
                    **scope,
                    plan_id=str(store.new_id()),
                    plan_code=plan_code,
                    case_number=case_number,
                    sku=sku,
                    product_name=product_name,
                    store_id=store_id,
                    store_name=store_name,
                    unit=unit,
                    unit_price_cny=unit_price,
                    lead_time_days=lead_days,
                    daily_sales=daily_sales,
                    current_stock=current_stock,
                    in_transit_stock=in_transit,
                    safety_stock=safety_stock,
                    pack_size=pack_size,
                    min_order_qty=min_qty,
                    budget_limit_cny=budget_limit,
                    recommended_qty=rec_qty,
                    estimated_cost_cny=est_cost,
                    constraint_feasible=feasible,
                    constraint_message=constraint_msg,
                    calculation_basis=basis,
                    stock_snapshot_version=1,
                    baseline_version="BL-2026Q4-V1",
                    status=status,
                    version=1,
                    created_at=now,
                    updated_at=now,
                    created_by=str(actor_id),
                )
            )
