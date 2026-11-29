from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.metering_models import (
    BudgetAdjustmentInput,
    BudgetAdjustmentPage,
    BudgetAdjustmentView,
    BudgetApprovalInput,
    BudgetScopeInput,
    BudgetScopePage,
    BudgetScopeView,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import RunScope, set_scope

type CurrentAuthorization = Callable[[Connection, TrustedExecutionContext, UUID, str], None]


class BudgetApprovalService:
    def __init__(self, engine: Engine, authorize: CurrentAuthorization) -> None:
        self.engine = engine
        self.authorize = authorize

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
        set_scope(
            connection,
            RunScope(context.environment_id, context.organization_id, context.resource_id),
        )

    def _once(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        payload: dict[str, Any],
        object_id: UUID,
    ) -> tuple[UUID, bool]:
        if not 1 <= len(key) <= 128:
            raise ValueError("预算请求幂等键长度无效")
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "operation": operation,
            "key": key,
            "digest": parameter_digest(payload),
            "object": object_id,
            "payload": payload,
        }
        created = connection.execute(
            text(
                "INSERT INTO metering.budget_command(environment_id,organization_id,principal_id,"
                "operation,client_key,request_hash,object_id,request_document) VALUES "
                "(:environment,:organization,:principal,:operation,:key,:digest,:object,:payload) "
                "ON CONFLICT DO NOTHING RETURNING object_id"
            ).bindparams(bindparam("payload", type_=JSONB)),
            values,
        ).scalar_one_or_none()
        if created is not None:
            return created, True
        prior = (
            connection.execute(
                text(
                    "SELECT object_id,request_hash FROM metering.budget_command WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND operation=:operation AND client_key=:key"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if prior["request_hash"] != values["digest"]:
            raise ValueError("预算幂等键已经绑定其他输入")
        return prior["object_id"], False

    def _row(
        self, connection: Connection, context: TrustedExecutionContext, scope_id: UUID
    ) -> RowMapping:
        return (
            connection.execute(
                text(
                    "SELECT * FROM metering.budget_scope WHERE environment_id=:environment "
                    "AND organization_id=:organization AND scope_id=:scope FOR UPDATE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "scope": scope_id,
                },
            )
            .mappings()
            .one()
        )

    def _view(self, row: RowMapping) -> BudgetScopeView:
        if any(
            row[name] is None
            for name in ("scope_kind", "subject_ref", "created_by", "latest_adjustment_ref")
        ):
            raise ValueError("预算范围缺少当前管理资料")
        return BudgetScopeView.model_validate(
            {
                "schema_version": "1.0.0",
                "environment_id": row["environment_id"],
                "organization_id": row["organization_id"],
                "scope_id": row["scope_id"],
                "parent_scope_id": row["parent_scope_id"],
                "scope_kind": row["scope_kind"],
                "subject_ref": row["subject_ref"],
                "currency": row["currency"],
                "limit_amount": None
                if row["state"] == "Draft"
                else format(row["limit_amount"], "f"),
                "confirmed_amount": format(row["confirmed_amount"], "f"),
                "reserved_amount": format(row["reserved_amount"], "f"),
                "state": row["state"],
                "valid_from": row["valid_from"],
                "valid_until": row["valid_until"],
                "approval_ref": row["approval_ref"],
                "approved_by": row["approved_by"],
                "approved_at": row["approved_at"],
                "latest_adjustment_ref": row["latest_adjustment_ref"],
                "version": str(row["version"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "created_by": row["created_by"],
            }
        )

    def create(
        self,
        context: TrustedExecutionContext,
        request: BudgetScopeInput,
        key: str,
        *,
        parent_context: TrustedExecutionContext | None = None,
    ) -> BudgetScopeView:
        if request.valid_until <= request.valid_from or not request.reason.strip():
            raise ValueError("预算申请期限或依据无效")
        if not request.evidence_refs:
            raise ValueError("预算申请需要证据")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            self.authorize(connection, context, context.organization_id, "budget_scope.create")
            if request.parent_scope_id is not None:
                if parent_context is None or (
                    parent_context.environment_id,
                    parent_context.organization_id,
                    parent_context.initiator_id,
                    parent_context.executor_id,
                    parent_context.purpose,
                ) != (
                    context.environment_id,
                    context.organization_id,
                    context.initiator_id,
                    context.executor_id,
                    context.purpose,
                ):
                    raise PermissionError("父预算需要当前主体的同范围授权")
                self.authorize(
                    connection, parent_context, request.parent_scope_id, "budget_scope.read"
                )
            scope_id, fresh = self._once(
                connection,
                context,
                "budget_scope.create",
                key,
                request.model_dump(mode="json"),
                uuid4(),
            )
            if not fresh:
                return self._view(self._row(connection, context, scope_id))
            if request.parent_scope_id is not None:
                parent = self._row(connection, context, request.parent_scope_id)
                if (
                    parent["state"] != "Active"
                    or parent["currency"] != request.currency
                    or not (
                        parent["valid_from"]
                        <= request.valid_from
                        < request.valid_until
                        <= parent["valid_until"]
                    )
                ):
                    raise ValueError("父预算状态、币种或期限无效")
            adjustment_id = uuid4()
            now = datetime.now(UTC)
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "scope": scope_id,
                "parent": request.parent_scope_id,
                "kind": request.scope_kind.value,
                "subject": request.subject_ref,
                "currency": request.currency,
                "start": request.valid_from,
                "end": request.valid_until,
                "actor": context.executor_id,
                "adjustment": adjustment_id,
                "amount": Decimal(request.requested_limit_amount),
                "reason": request.reason,
                "evidence": [str(item) for item in request.evidence_refs],
                "now": now,
            }
            connection.execute(
                text(
                    "INSERT INTO metering.budget_scope(environment_id,organization_id,scope_id,"
                    "parent_scope_id,currency,limit_amount,valid_from,valid_until,approval_ref,"
                    "scope_kind,subject_ref,state,created_by,created_at,updated_at,"
                    "latest_adjustment_ref) VALUES(:environment,:organization,:scope,:parent,"
                    ":currency,0,:start,:end,NULL,:kind,:subject,'Draft',:actor,:now,:now,:adjustment)"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO metering.budget_adjustment(environment_id,organization_id,"
                    "adjustment_id,scope_id,expected_scope_version,requested_limit_amount,currency,"
                    "valid_from,valid_until,reason,evidence_refs,state,created_by,created_at,"
                    "updated_at) "
                    "VALUES(:environment,:organization,:adjustment,:scope,1,:amount,:currency,"
                    ":start,:end,:reason,:evidence,'Pending',:actor,:now,:now)"
                ).bindparams(bindparam("evidence", type_=JSONB)),
                values,
            )
            return self._view(self._row(connection, context, scope_id))

    def _adjustment(
        self, connection: Connection, context: TrustedExecutionContext, adjustment_id: UUID
    ) -> BudgetAdjustmentView:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM metering.budget_adjustment WHERE environment_id=:environment "
                    "AND organization_id=:organization AND adjustment_id=:adjustment"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "adjustment": adjustment_id,
                },
            )
            .mappings()
            .one()
        )
        return BudgetAdjustmentView.model_validate(
            {
                **{
                    field: row[field]
                    for field in BudgetAdjustmentView.model_fields
                    if field != "schema_version"
                },
                "schema_version": "1.0.0",
                "version": str(row["version"]),
                "expected_scope_version": str(row["expected_scope_version"]),
                "requested_limit_amount": format(row["requested_limit_amount"], "f"),
            }
        )

    def request_adjustment(
        self,
        context: TrustedExecutionContext,
        scope_id: UUID,
        request: BudgetAdjustmentInput,
        key: str,
    ) -> BudgetAdjustmentView:
        if request.valid_until <= request.valid_from or not request.reason.strip():
            raise ValueError("预算调整期限或依据无效")
        if not request.evidence_refs:
            raise ValueError("预算调整需要证据")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            self.authorize(connection, context, scope_id, "budget_scope.request")
            adjustment_id, fresh = self._once(
                connection,
                context,
                "budget_scope.request",
                key,
                {"scope_id": str(scope_id), "input": request.model_dump(mode="json")},
                uuid4(),
            )
            if not fresh:
                return self._adjustment(connection, context, adjustment_id)
            scope = self._row(connection, context, scope_id)
            if str(scope["version"]) != request.expected_version:
                raise ValueError("预算范围版本已经变化")
            if scope["state"] not in {"Draft", "Active"}:
                raise ValueError("当前预算范围不能申请调整")
            if scope["created_by"] is None:
                raise ValueError("预算范围缺少当前管理资料")
            now = datetime.now(UTC)
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "scope": scope_id,
                "adjustment": adjustment_id,
                "version": int(scope["version"]) + 1,
                "amount": Decimal(request.requested_limit_amount),
                "currency": scope["currency"],
                "start": request.valid_from,
                "end": request.valid_until,
                "reason": request.reason,
                "evidence": [str(item) for item in request.evidence_refs],
                "actor": context.executor_id,
                "now": now,
            }
            connection.execute(
                text(
                    "UPDATE metering.budget_adjustment SET state='Superseded',version=version+1,"
                    "updated_at=:now WHERE environment_id=:environment AND "
                    "organization_id=:organization AND scope_id=:scope AND state='Pending'"
                ),
                values,
            )
            connection.execute(
                text(
                    "UPDATE metering.budget_scope SET version=:version,updated_at=:now,"
                    "latest_adjustment_ref=:adjustment WHERE environment_id=:environment "
                    "AND organization_id=:organization AND scope_id=:scope"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO metering.budget_adjustment(environment_id,organization_id,"
                    "adjustment_id,scope_id,expected_scope_version,requested_limit_amount,currency,"
                    "valid_from,valid_until,reason,evidence_refs,state,created_by,created_at,"
                    "updated_at) VALUES(:environment,:organization,:adjustment,:scope,:version,"
                    ":amount,:currency,:start,:end,:reason,:evidence,'Pending',:actor,:now,:now)"
                ).bindparams(bindparam("evidence", type_=JSONB)),
                values,
            )
            return self._adjustment(connection, context, adjustment_id)

    def decide_adjustment(
        self,
        context: TrustedExecutionContext,
        adjustment_id: UUID,
        request: BudgetApprovalInput,
        key: str,
    ) -> BudgetScopeView:
        if not request.reason.strip() or not request.evidence_refs:
            raise ValueError("预算审批需要处理依据及证据")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            self.authorize(connection, context, adjustment_id, "budget_adjustment.approve")
            adjustment = self._adjustment(connection, context, adjustment_id)
            scope_id = adjustment.scope_id
            _, fresh = self._once(
                connection,
                context,
                "budget_adjustment.approve",
                key,
                {"adjustment_id": str(adjustment_id), "input": request.model_dump(mode="json")},
                scope_id,
            )
            if not fresh:
                return self._view(self._row(connection, context, scope_id))
            family_values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "scope": scope_id,
            }
            parent_id = connection.execute(
                text(
                    "SELECT parent_scope_id FROM metering.budget_scope WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND scope_id=:scope"
                ),
                family_values,
            ).scalar_one()
            child_query = text(
                "SELECT scope_id FROM metering.budget_scope WHERE environment_id=:environment "
                "AND organization_id=:organization AND parent_scope_id=:scope"
            )
            child_ids = set(connection.execute(child_query, family_values).scalars())
            family_ids = {scope_id, *child_ids}
            if parent_id is not None:
                family_ids.add(parent_id)
            family = (
                connection.execute(
                    text(
                        "SELECT * FROM metering.budget_scope WHERE environment_id=:environment "
                        "AND organization_id=:organization AND scope_id=ANY(:ids) "
                        "ORDER BY scope_id FOR UPDATE"
                    ),
                    {**family_values, "ids": sorted(family_ids)},
                )
                .mappings()
                .all()
            )
            if set(connection.execute(child_query, family_values).scalars()) != child_ids:
                raise ValueError("预算子范围已经变化")
            by_id = {row["scope_id"]: row for row in family}
            scope = by_id[scope_id]
            adjustment = self._adjustment(connection, context, adjustment_id)
            if (
                adjustment.state.value != "Pending"
                or adjustment.version != request.expected_version
                or adjustment.expected_scope_version != request.expected_scope_version
                or str(scope["version"]) != request.expected_scope_version
                or scope["latest_adjustment_ref"] != adjustment_id
            ):
                raise ValueError("预算申请或预算范围版本已经变化")
            if adjustment.created_by in {context.initiator_id, context.executor_id}:
                raise PermissionError("申请人不能审批本人预算申请")
            if request.decision.value == "APPROVE":
                if scope["parent_scope_id"] is not None:
                    parent = by_id[scope["parent_scope_id"]]
                    if (
                        parent["state"] != "Active"
                        or parent["currency"] != scope["currency"]
                        or not (
                            parent["valid_from"] <= adjustment.valid_from
                            and adjustment.valid_until <= parent["valid_until"]
                        )
                    ):
                        raise ValueError("批准期限或币种超出父预算")
                children = connection.execute(
                    text(
                        "SELECT scope_id FROM metering.budget_scope WHERE "
                        "environment_id=:environment AND organization_id=:organization "
                        "AND parent_scope_id=:scope AND state IN ('Draft','Active') "
                        "AND (valid_from<:start OR valid_until>:end) LIMIT 1"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "scope": scope_id,
                        "start": adjustment.valid_from,
                        "end": adjustment.valid_until,
                    },
                ).scalar_one_or_none()
                if children is not None:
                    raise ValueError("批准期限不包含现有子预算")
                if adjustment.valid_until <= datetime.now(UTC):
                    raise ValueError("预算申请期限已经结束")
            now = datetime.now(UTC)
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "scope": scope_id,
                "adjustment": adjustment_id,
                "reviewer": context.executor_id,
                "approval": uuid4(),
                "reason": request.reason,
                "evidence": [str(item) for item in request.evidence_refs],
                "state": "Approved" if request.decision.value == "APPROVE" else "Rejected",
                "now": now,
                "version": int(scope["version"]) + 1,
                "amount": Decimal(adjustment.requested_limit_amount),
                "start": adjustment.valid_from,
                "end": adjustment.valid_until,
            }
            connection.execute(
                text(
                    "UPDATE metering.budget_adjustment SET state=:state,version=version+1,"
                    "reviewed_by=:reviewer,reviewed_at=:now,approval_ref=:approval,"
                    "review_reason=:reason,review_evidence_refs=:evidence,updated_at=:now "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND adjustment_id=:adjustment AND state='Pending'"
                ).bindparams(bindparam("evidence", type_=JSONB)),
                values,
            )
            if request.decision.value == "APPROVE":
                connection.execute(
                    text(
                        "UPDATE metering.budget_scope SET state='Active',limit_amount=:amount,"
                        "valid_from=:start,valid_until=:end,approval_ref=:approval,"
                        "approved_by=:reviewer,approved_at=:now,version=:version,updated_at=:now "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND scope_id=:scope"
                    ),
                    values,
                )
                connection.execute(
                    text(
                        "INSERT INTO metering.budget_decision(environment_id,organization_id,"
                        "scope_id,version,decision_ref,actor_id,reason,limit_amount) VALUES "
                        "(:environment,:organization,:scope,:version,:approval,:reviewer,:reason,:amount)"
                    ),
                    values,
                )
            else:
                connection.execute(
                    text(
                        "UPDATE metering.budget_scope SET version=:version,updated_at=:now "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND scope_id=:scope"
                    ),
                    values,
                )
            return self._view(self._row(connection, context, scope_id))

    def list_scopes(self, context: TrustedExecutionContext, *, limit: int = 50) -> BudgetScopePage:
        if not 1 <= limit <= 100:
            raise ValueError("预算查询数量无效")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            rows = list(
                connection.execute(
                    text(
                        "SELECT * FROM metering.budget_scope WHERE environment_id=:environment "
                        "AND organization_id=:organization AND scope_kind IS NOT NULL "
                        "ORDER BY created_at DESC,scope_id "
                        "LIMIT :limit"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "limit": limit,
                    },
                ).mappings()
            )
            items = [self._view(row) for row in rows]
        return BudgetScopePage(items=items, next_cursor=None, as_of=datetime.now(UTC))

    def scope(self, context: TrustedExecutionContext, scope_id: UUID) -> BudgetScopeView:
        with self.engine.begin() as connection:
            return self.scope_in_transaction(connection, context, scope_id)

    def scope_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, scope_id: UUID
    ) -> BudgetScopeView:
        if not connection.in_transaction():
            raise ValueError("预算范围读取需要当前事务")
        self._scope(connection, context)
        self.authorize(connection, context, scope_id, "budget_scope.read")
        row = (
            connection.execute(
                text(
                    "SELECT * FROM metering.budget_scope WHERE environment_id=:environment "
                    "AND organization_id=:organization AND scope_id=:scope "
                    "AND scope_kind IS NOT NULL FOR SHARE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "scope": scope_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise LookupError("当前范围没有对应预算")
        return self._view(row)

    def list_adjustments(
        self,
        context: TrustedExecutionContext,
        *,
        scope_id: UUID | None = None,
        state: str | None = None,
        limit: int = 50,
    ) -> BudgetAdjustmentPage:
        if not 1 <= limit <= 100:
            raise ValueError("预算申请查询数量无效")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "limit": limit,
            }
            clauses: list[str] = []
            if scope_id is not None:
                clauses.append("scope_id=:scope")
                parameters["scope"] = scope_id
            if state is not None:
                clauses.append("state=:state")
                parameters["state"] = state
            clause = "".join(" AND " + item for item in clauses)
            rows = list(
                connection.execute(
                    text(
                        "SELECT * FROM metering.budget_adjustment WHERE "
                        "environment_id=:environment AND organization_id=:organization"
                        + clause
                        + " ORDER BY created_at DESC,adjustment_id LIMIT :limit"
                    ),
                    parameters,
                ).mappings()
            )
            items = [self._adjustment_from_row(row) for row in rows]
        return BudgetAdjustmentPage(items=items, next_cursor=None, as_of=datetime.now(UTC))

    def adjustment(
        self, context: TrustedExecutionContext, adjustment_id: UUID
    ) -> BudgetAdjustmentView:
        with self.engine.begin() as connection:
            self._scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM metering.budget_adjustment WHERE "
                        "environment_id=:environment AND organization_id=:organization "
                        "AND adjustment_id=:adjustment"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "adjustment": adjustment_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise LookupError("当前范围没有对应预算申请")
            return self._adjustment_from_row(row)

    def _adjustment_from_row(self, row: RowMapping) -> BudgetAdjustmentView:
        return BudgetAdjustmentView.model_validate(
            {
                **{
                    field: row[field]
                    for field in BudgetAdjustmentView.model_fields
                    if field != "schema_version"
                },
                "schema_version": "1.0.0",
                "version": str(row["version"]),
                "expected_scope_version": str(row["expected_scope_version"]),
                "requested_limit_amount": format(row["requested_limit_amount"], "f"),
            }
        )
