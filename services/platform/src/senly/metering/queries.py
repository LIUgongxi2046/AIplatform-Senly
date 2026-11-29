from contextlib import nullcontext
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.metering_models import (
    BudgetReservationState,
    BudgetReservationView,
    InitiatorType,
    MeteringNativeUsageEntry,
    ModelCallAttribution,
    ModelCallConfiguration,
    ModelCallPage,
    ModelCallSendState,
    ModelCallUsageState,
    ModelCallView,
    TriggerOrigin,
)
from senly.contracts.runtime_models import RunStepSpan
from senly.identity.models import TrustedExecutionContext
from senly.metering.models import HistoricalAttribution, PriceDefinition
from senly.model_gateway.errors import ModelUnavailable


class UsageSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: UUID
    calls: int
    input_tokens: str
    output_tokens: str
    cache_read_tokens: str
    confirmed_amount: str
    reserved_amount: str
    unknown_calls: int
    pending_calls: int
    currency: str


class UsageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[UsageSummaryItem]
    as_of: AwareDatetime


class ModelUsageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: UUID
    calls: int
    input_tokens: str
    output_tokens: str
    confirmed_amount: str
    reserved_amount: str
    unknown_calls: int
    pending_calls: int
    currency: str
    average_latency_ms: None = None
    as_of: AwareDatetime


def _scope(connection: Connection, context: TrustedExecutionContext) -> None:
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        ),
        {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        },
    )


class MeteringQueries:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def run_step_spans(
        self, context: TrustedExecutionContext, run_id: UUID,
    ) -> list[RunStepSpan]:
        if (context.action, context.resource_id) != ("run.read", run_id):
            raise PermissionError("调用链路查询需要原运行读取授权")
        with self.engine.begin() as connection:
            _scope(connection, context)
            rows = connection.execute(text("""
                SELECT c.run_id,c.step_id,c.call_id,c.trace_id,c.span_id
                FROM metering.model_call c JOIN runtime.run r
                USING(environment_id,organization_id,run_id)
                WHERE c.environment_id=:environment AND c.organization_id=:organization
                  AND c.run_id=:run_id AND r.purpose=:purpose
                ORDER BY c.created_at,c.call_id
            """), {
                "environment": context.environment_id, "organization": context.organization_id,
                "run_id": run_id, "purpose": context.purpose,
            }).mappings()
            return [RunStepSpan(
                run_id=row["run_id"], step_id=row["step_id"], call_id=row["call_id"],
                trace_id=row["trace_id"].hex, span_id=row["span_id"].hex[:16],
            ) for row in rows]

    def _summary_rows(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        since: datetime,
        until: datetime,
        application_id: UUID | None,
        model_id: UUID | None = None,
    ) -> list[RowMapping]:
        _scope(connection, context)
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "since": since,
            "until": until,
        }
        clause = ""
        if application_id is not None:
            clause += " AND r.application_id=:application"
            parameters["application"] = application_id
        if model_id is not None:
            clause += " AND c.model_id=:model"
            parameters["model"] = model_id
        return list(
            connection.execute(
                text(
                    "SELECT c.*,r.application_id FROM metering.model_call c JOIN runtime.run r "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                    "AND c.created_at>=:since AND c.created_at<:until"
                    + clause
                    + " ORDER BY c.created_at,c.call_id"
                ),
                parameters,
            ).mappings()
        )

    def _latest_usage(
        self, connection: Connection, context: TrustedExecutionContext, call_ids: list[UUID]
    ) -> dict[UUID, dict[str, Any]]:
        if not call_ids:
            return {}
        _scope(connection, context)
        rows = connection.execute(
            text(
                "SELECT DISTINCT ON (call_id) call_id,document FROM metering.usage_record "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND call_id=ANY(:calls) ORDER BY call_id,correction_version DESC"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "calls": call_ids,
            },
        )
        return {
            cast(UUID, row.call_id): cast(dict[str, Any], row.document) for row in rows
        }

    def _reservations(
        self, connection: Connection, context: TrustedExecutionContext, call_ids: list[UUID]
    ) -> dict[UUID, list[RowMapping]]:
        if not call_ids:
            return {}
        _scope(connection, context)
        rows = connection.execute(
            text(
                "SELECT * FROM metering.reservation WHERE environment_id=:environment "
                "AND organization_id=:organization AND call_id=ANY(:calls) "
                "ORDER BY call_id,scope_id"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "calls": call_ids,
            },
        ).mappings()
        grouped: dict[UUID, list[RowMapping]] = {}
        for row in rows:
            grouped.setdefault(row["call_id"], []).append(row)
        return grouped

    def summary(
        self,
        context: TrustedExecutionContext,
        *,
        since: datetime,
        until: datetime,
        application_id: UUID | None = None,
        model_id: UUID | None = None,
    ) -> UsageSummary:
        if until <= since:
            raise ValueError("计量汇总期限无效")
        with self.engine.begin() as connection:
            rows = self._summary_rows(
                connection, context, since, until, application_id, model_id
            )
            usage = self._latest_usage(
                connection, context, [row["call_id"] for row in rows]
            )
            reservations = self._reservations(
                connection, context, [row["call_id"] for row in rows]
            )
        items: dict[UUID, dict[str, Any]] = {}
        for row in rows:
            key = row["application_id"]
            item = items.setdefault(
                key,
                {
                    "input": Decimal(0),
                    "output": Decimal(0),
                    "cache": Decimal(0),
                    "confirmed": Decimal(0),
                    "reserved": Decimal(0),
                    "calls": 0,
                    "unknown": 0,
                    "pending": 0,
                    "currency": row["currency"],
                },
            )
            if row["currency"] != item["currency"]:
                raise ValueError("当前计量汇总包含多种币种")
            item["calls"] += 1
            document = usage.get(row["call_id"])
            if document is not None:
                evidence = cast(dict[str, Any], document.get("evidence") or {})
                for raw_entry in cast(list[Any], evidence.get("native_usage") or []):
                    entry_model = MeteringNativeUsageEntry.model_validate(raw_entry)
                    if entry_model.state.value != "Known" or entry_model.quantity is None:
                        continue
                    if entry_model.accounting_role.value == "SUBSET":
                        continue
                    quantity = Decimal(entry_model.quantity)
                    if entry_model.category.value == "INPUT":
                        item["input"] = cast(Decimal, item["input"]) + quantity
                    elif entry_model.category.value == "OUTPUT":
                        item["output"] = cast(Decimal, item["output"]) + quantity
                    elif entry_model.category.value == "CACHE_READ":
                        item["cache"] = cast(Decimal, item["cache"]) + quantity
            if row["usage_state"] in {"Known", "Reconciled"} and row["actual_amount"] is not None:
                item["confirmed"] = cast(Decimal, item["confirmed"]) + Decimal(row["actual_amount"])
            if row["usage_state"] in {"Unknown", "Pending"} or row["send_state"] == "SendUnknown":
                item["unknown"] = cast(int, item["unknown"]) + 1
            if row["usage_state"] == "Pending":
                item["pending"] = cast(int, item["pending"]) + 1
            for reservation in reservations.get(row["call_id"], []):
                if reservation["status"] == "Open":
                    item["reserved"] = cast(Decimal, item["reserved"]) + Decimal(
                        reservation["amount"]
                    )
        return UsageSummary(
            items=[
                UsageSummaryItem(
                    application_id=key,
                    calls=item["calls"],
                    input_tokens=str(item["input"]),
                    output_tokens=str(item["output"]),
                    cache_read_tokens=str(item["cache"]),
                    confirmed_amount=str(item["confirmed"]),
                    reserved_amount=str(item["reserved"]),
                    unknown_calls=item["unknown"],
                    pending_calls=item["pending"],
                    currency=item["currency"],
                )
                for key, item in items.items()
            ],
            as_of=datetime.now(UTC),
        )

    def model_summary(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        *,
        since: datetime,
        until: datetime,
    ) -> ModelUsageSummary:
        summary = self.summary(
            context, since=since, until=until, model_id=model_id
        )
        currency = next((item.currency for item in summary.items), "CNY")
        return ModelUsageSummary(
            model_id=model_id,
            calls=sum(item.calls for item in summary.items),
            input_tokens=str(
                sum(Decimal(item.input_tokens) for item in summary.items)
            ),
            output_tokens=str(
                sum(Decimal(item.output_tokens) for item in summary.items)
            ),
            confirmed_amount=str(
                sum(Decimal(item.confirmed_amount) for item in summary.items)
            ),
            reserved_amount=str(
                sum(Decimal(item.reserved_amount) for item in summary.items)
            ),
            unknown_calls=sum(item.unknown_calls for item in summary.items),
            pending_calls=sum(item.pending_calls for item in summary.items),
            currency=currency,
            as_of=summary.as_of,
        )

    def model_totals(
        self, context: TrustedExecutionContext, *, since: datetime, until: datetime
    ) -> list[ModelUsageSummary]:
        if until <= since:
            raise ValueError("计量汇总期限无效")
        with self.engine.begin() as connection:
            _scope(connection, context)
            rows = list(
                connection.execute(
                    text(
                        "SELECT c.* FROM metering.model_call c WHERE "
                        "c.environment_id=:environment AND c.organization_id=:organization "
                        "AND c.created_at>=:since AND c.created_at<:until "
                        "ORDER BY c.created_at,c.call_id"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "since": since,
                        "until": until,
                    },
                ).mappings()
            )
            usage = self._latest_usage(
                connection, context, [row["call_id"] for row in rows]
            )
            reservations = self._reservations(
                connection, context, [row["call_id"] for row in rows]
            )
        grouped: dict[UUID, dict[str, Any]] = {}
        for row in rows:
            item = grouped.setdefault(
                row["model_id"],
                {
                    "calls": 0,
                    "input": Decimal(0),
                    "output": Decimal(0),
                    "confirmed": Decimal(0),
                    "reserved": Decimal(0),
                    "unknown": 0,
                    "pending": 0,
                    "currency": row["currency"],
                },
            )
            item["calls"] = cast(int, item["calls"]) + 1
            document = usage.get(row["call_id"])
            if document is not None:
                evidence = cast(dict[str, Any], document.get("evidence") or {})
                for raw in cast(list[Any], evidence.get("native_usage") or []):
                    entry = MeteringNativeUsageEntry.model_validate(raw)
                    if entry.state.value != "Known" or entry.quantity is None:
                        continue
                    if entry.accounting_role.value == "SUBSET":
                        continue
                    if entry.category.value == "INPUT":
                        item["input"] = cast(Decimal, item["input"]) + Decimal(entry.quantity)
                    elif entry.category.value == "OUTPUT":
                        item["output"] = cast(Decimal, item["output"]) + Decimal(entry.quantity)
            if row["usage_state"] in {"Known", "Reconciled"} and row["actual_amount"] is not None:
                item["confirmed"] = cast(Decimal, item["confirmed"]) + Decimal(
                    row["actual_amount"]
                )
            if row["usage_state"] in {"Unknown", "Pending"} or row["send_state"] == "SendUnknown":
                item["unknown"] = cast(int, item["unknown"]) + 1
            if row["usage_state"] == "Pending":
                item["pending"] = cast(int, item["pending"]) + 1
            for reservation in reservations.get(row["call_id"], []):
                if reservation["status"] == "Open":
                    item["reserved"] = cast(Decimal, item["reserved"]) + Decimal(
                        reservation["amount"]
                    )
        as_of = datetime.now(UTC)
        return [
            ModelUsageSummary(
                model_id=model_id,
                calls=cast(int, item["calls"]),
                input_tokens=str(item["input"]),
                output_tokens=str(item["output"]),
                confirmed_amount=str(item["confirmed"]),
                reserved_amount=str(item["reserved"]),
                unknown_calls=cast(int, item["unknown"]),
                pending_calls=cast(int, item["pending"]),
                currency=cast(str, item["currency"]),
                as_of=as_of,
            )
            for model_id, item in grouped.items()
        ]

    def calls(
        self,
        context: TrustedExecutionContext,
        *,
        call_id: UUID | None = None,
        run_id: UUID | None = None,
        application_id: UUID | None = None,
        mine: bool = False,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 50,
        connection: Connection | None = None,
    ) -> ModelCallPage:
        if limit < 1 or limit > 100:
            raise ValueError("计量查询数量无效")
        if since is not None and until is not None and until <= since:
            raise ValueError("计量查询的结束时间必须晚于开始时间")
        if connection is not None and not connection.in_transaction():
            raise ValueError("调用计量读取需要当前事务")
        transaction = self.engine.begin() if connection is None else nullcontext(connection)
        with transaction as connection:
            _scope(connection, context)
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "limit": limit,
            }
            clauses: list[str] = []
            if mine:
                clauses.append(
                    "(ra.attribution->>'initiator_id'=:person "
                    "OR ra.attribution->>'responsible_employee_id'=:person)"
                )
                parameters["person"] = str(context.initiator_id)
            if since is not None:
                clauses.append("c.created_at>=:since")
                parameters["since"] = since
            if until is not None:
                clauses.append("c.created_at<:until")
                parameters["until"] = until
            if call_id is not None:
                clauses.append("c.call_id=:call")
                parameters["call"] = call_id
            if run_id is not None:
                clauses.append("c.run_id=:run")
                parameters["run"] = run_id
            if application_id is not None:
                clauses.append("r.application_id=:application")
                parameters["application"] = application_id
            clause = "".join(" AND " + item for item in clauses)
            rows = list(
                connection.execute(
                    text(
                        "SELECT c.*,r.application_id,r.manifest_id,r.purpose,r.session_id,"
                        "r.parent_run_id,ra.attribution,p.definition AS price_definition "
                        "FROM metering.model_call c "
                        "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                        "JOIN metering.run_account ra "
                        "USING(environment_id,organization_id,run_id) "
                        "JOIN metering.pricing p "
                        "USING(environment_id,organization_id,pricing_version) "
                        "WHERE c.environment_id=:environment AND c.organization_id=:organization"
                        + clause
                        + " ORDER BY c.created_at DESC,c.call_id DESC LIMIT :limit"
                    ),
                    parameters,
                ).mappings()
            )
            items = [self._view(connection, context, row) for row in rows]
        return ModelCallPage(items=items, next_cursor=None, as_of=datetime.now(UTC))

    def call(
        self, context: TrustedExecutionContext, call_id: UUID, *,
        connection: Connection | None = None,
    ) -> ModelCallView:
        page = self.calls(context, call_id=call_id, limit=1, connection=connection)
        if not page.items:
            raise ModelUnavailable("当前范围没有对应调用计量记录")
        return page.items[0]

    def _view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> ModelCallView:
        _scope(connection, context)
        usage = self._latest_usage(connection, context, [row["call_id"]]).get(row["call_id"])
        reservations = self._reservations(connection, context, [row["call_id"]]).get(
            row["call_id"], []
        )
        response_ref = connection.execute(
            text(
                "SELECT response_ref FROM model_gateway.response WHERE environment_id=:environment "
                "AND organization_id=:organization AND call_id=:call ORDER BY created_at "
                "DESC,response_ref DESC LIMIT 1"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "call": row["call_id"],
            },
        ).scalar_one_or_none()
        corrections = list(
            connection.execute(
                text(
                    "SELECT record_id FROM metering.usage_record WHERE environment_id=:environment "
                    "AND organization_id=:organization AND call_id=:call AND correction_version>1 "
                    "ORDER BY correction_version"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "call": row["call_id"],
                },
            ).scalars()
        )
        price = PriceDefinition.model_validate(row["price_definition"])
        historical = HistoricalAttribution.model_validate(row["attribution"])
        configuration = ModelCallConfiguration.model_validate(
            {
                **row["configuration"],
                "model_id": row["model_id"],
                "model_revision": str(row["model_revision"]),
                "model_version": row["model_version"],
                "pricing_version": row["pricing_version"],
            }
        )
        attribution = ModelCallAttribution(
            initiator_type=InitiatorType(historical.principal_kind),
            initiator_id=historical.initiator_id,
            executor_id=row["executor_id"],
            initiator_employee_id=(
                historical.initiator_id if historical.principal_kind == "EMPLOYEE" else None
            ),
            service_principal_id=(
                historical.initiator_id if historical.principal_kind == "SERVICE" else None
            ),
            owner_org_id=context.organization_id,
            department_id=historical.department_id,
            responsible_employee_id=historical.responsible_employee_id,
            cost_center_id=historical.cost_center_id,
            organization_snapshot_ref=historical.organization_snapshot_ref,
            trigger_origin=TriggerOrigin.INTERACTIVE,
            schedule_id=None,
            delegation_id=None,
        )
        native_usage: list[MeteringNativeUsageEntry] = []
        if usage is not None:
            evidence = cast(dict[str, Any], usage.get("evidence") or {})
            native_usage = [
                MeteringNativeUsageEntry.model_validate(raw)
                for raw in cast(list[Any], evidence.get("native_usage") or [])
            ]
        reservation_views = [
            BudgetReservationView(
                scope_id=item["scope_id"],
                call_id=item["call_id"],
                amount=format(item["amount"], "f"),
                currency=row["currency"],
                status=BudgetReservationState(item["status"]),
                version=str(item["version"]),
                estimate_basis_ref=row["pricing_version"],
                settled_amount=(
                    format(item["amount"], "f") if item["status"] == "Settled" else None
                ),
                resolution_ref=(
                    row["pricing_version"] if item["status"] == "Settled" else None
                ),
            )
            for item in reservations
        ]
        if not reservation_views:
            raise ModelUnavailable("调用记录缺少预算预占")
        return ModelCallView(
            schema_version="1.0.0",
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            version=str(row["version"]),
            created_at=row["created_at"],
            created_by=row["initiator_id"],
            updated_at=row["sending_at"] or row["created_at"],
            call_id=row["call_id"],
            run_id=row["run_id"],
            step_id=row["step_id"],
            parent_call_id=row["original_call_id"],
            application_id=row["application_id"],
            execution_manifest_id=row["manifest_id"],
            attribution=attribution,
            configuration=configuration,
            purpose=row["purpose"] or context.purpose,
            request_id=row["trace_id"],
            trace_id=row["trace_id"].hex,
            span_id=row["span_id"].hex[:16],
            provider_request_id=row["provider_request_id"],
            send_state=ModelCallSendState(row["send_state"]),
            usage_state=ModelCallUsageState(row["usage_state"]),
            sent_at=row["sending_at"],
            finished_at=None,
            request_ref=f"call:{row['call_id']}",
            response_ref=str(response_ref) if response_ref is not None else None,
            raw_usage_ref=str(row["raw_usage_ref"]) if row["raw_usage_ref"] is not None else None,
            usage_definition_ref=price.usage_mapping_ref,
            native_usage=native_usage,
            actual_amount=(
                format(row["actual_amount"], "f") if row["actual_amount"] is not None else None
            ),
            currency=row["currency"],
            cost_source_ref=str(price.source_ref),
            reservations=reservation_views,
            reconciliation_ref=None,
            correction_refs=corrections,
            error=None,
        )
