from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.signing import parameter_digest
from senly.metering.budget import Amount, BudgetBalance
from senly.metering.models import (
    BudgetDefinition,
    CallPreparation,
    HistoricalAttribution,
    PriceDefinition,
    UsageEvidence,
)
from senly.runtime.results import RunScope, set_scope

amount_adapter = TypeAdapter(Amount)


class MeteringStore:
    def _run(self, connection: Connection, scope: RunScope) -> RowMapping:
        set_scope(connection, scope)
        return (
            connection.execute(
                text(
                    "SELECT * FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
                ),
                scope.parameters(),
            )
            .mappings()
            .one()
        )

    def create_budget(
        self,
        connection: Connection,
        scope: RunScope,
        definition: BudgetDefinition,
        actor_id: UUID,
        reason: str,
    ) -> None:
        if not reason.strip():
            raise ValueError("预算批准需要处理依据")
        set_scope(connection, scope)
        values = {**scope.parameters(), **definition.model_dump()}
        if definition.parent_scope_id is not None:
            parent = (
                connection.execute(
                    text(
                        "SELECT * FROM metering.budget_scope WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id "
                        "AND scope_id=:parent_scope_id FOR SHARE"
                    ),
                    values,
                )
                .mappings()
                .one()
            )
            if parent["currency"] != definition.currency or not (
                parent["valid_from"]
                <= definition.valid_from
                < definition.valid_until
                <= parent["valid_until"]
            ):
                raise ValueError("子预算的币种或期限超出父范围")
        connection.execute(
            text(
                "INSERT INTO metering.budget_scope(environment_id,organization_id,scope_id,"
                "parent_scope_id,currency,limit_amount,valid_from,valid_until,approval_ref) "
                "VALUES(:environment_id,:organization_id,:scope_id,:parent_scope_id,:currency,"
                ":limit_amount,:valid_from,:valid_until,:approval_ref)"
            ),
            values,
        )
        self._budget_decision(
            connection,
            {
                **values,
                "version": 1,
                "decision_ref": definition.approval_ref,
                "actor_id": actor_id,
                "reason": reason,
            },
        )

    def _budget_decision(self, connection: Connection, values: dict[str, Any]) -> None:
        connection.execute(
            text(
                "INSERT INTO metering.budget_decision(environment_id,organization_id,scope_id,"
                "version,decision_ref,actor_id,reason,limit_amount) VALUES(:environment_id,"
                ":organization_id,:scope_id,:version,:decision_ref,:actor_id,:reason,:limit_amount)"
            ),
            values,
        )

    def change_limit(
        self,
        connection: Connection,
        scope: RunScope,
        scope_id: UUID,
        *,
        expected_version: int,
        limit_amount: Decimal,
        decision_ref: UUID,
        actor_id: UUID,
        reason: str,
    ) -> RowMapping:
        set_scope(connection, scope)
        amount = amount_adapter.validate_python(limit_amount)
        if not reason.strip():
            raise ValueError("预算调整需要处理依据")
        values = {
            **scope.parameters(),
            "scope_id": scope_id,
            "version": expected_version,
            "limit_amount": amount,
            "decision_ref": decision_ref,
            "actor_id": actor_id,
            "reason": reason,
        }
        row = (
            connection.execute(
                text(
                    "UPDATE metering.budget_scope SET limit_amount=:limit_amount,"
                    "approval_ref=:decision_ref,version=version+1 "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND scope_id=:scope_id "
                    "AND version=:version RETURNING *"
                ),
                values,
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ValueError("预算版本已经变化")
        self._budget_decision(connection, {**values, "version": row["version"]})
        return row

    def register_price(
        self, connection: Connection, scope: RunScope, price: PriceDefinition
    ) -> None:
        set_scope(connection, scope)
        connection.execute(
            text(
                "INSERT INTO metering.pricing(environment_id,organization_id,pricing_version,"
                "currency,definition) VALUES(:environment_id,:organization_id,:pricing_version,"
                ":currency,:definition)"
            ).bindparams(bindparam("definition", type_=JSONB)),
            {
                **scope.parameters(),
                "pricing_version": price.pricing_version,
                "currency": price.currency,
                "definition": price.model_dump(mode="json"),
            },
        )

    def bind_run(
        self,
        connection: Connection,
        scope: RunScope,
        budget_scope_id: UUID,
        attribution: HistoricalAttribution,
    ) -> None:
        run = self._run(connection, scope)
        if attribution.initiator_id != run["initiator_id"] or (
            attribution.captured_at > run["created_at"]
        ):
            raise ValueError("费用归属需要任务创建时有效的原发起主体快照")
        existing = (
            connection.execute(
                text(
                    "SELECT budget_scope_id,attribution FROM metering.run_account "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if existing["budget_scope_id"] != budget_scope_id or (
                existing["attribution"] != attribution.model_dump(mode="json")
            ):
                raise ValueError("原任务已经绑定其他预算范围或历史发起归属")
            return
        root_run_id = scope.run_id
        if run["parent_run_id"] is not None:
            parent = (
                connection.execute(
                    text(
                        "SELECT * FROM metering.run_account WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:parent"
                    ),
                    {**scope.parameters(), "parent": run["parent_run_id"]},
                )
                .mappings()
                .one()
            )
            if parent["budget_scope_id"] != budget_scope_id or (
                parent["attribution"] != attribution.model_dump(mode="json")
            ):
                raise ValueError("子任务必须保留父任务预算及历史发起归属")
            root_run_id = parent["root_run_id"]
        connection.execute(
            text(
                "INSERT INTO metering.run_account(environment_id,organization_id,run_id,"
                "root_run_id,budget_scope_id,organization_snapshot_ref,attribution) "
                "VALUES(:environment_id,:organization_id,:run_id,:root,:budget,:snapshot,:attribution)"
            ).bindparams(bindparam("attribution", type_=JSONB)),
            {
                **scope.parameters(),
                "root": root_run_id,
                "budget": budget_scope_id,
                "snapshot": attribution.organization_snapshot_ref,
                "attribution": attribution.model_dump(mode="json"),
            },
        )

    def _budgets(self, connection: Connection, scope: RunScope, leaf_id: UUID) -> list[RowMapping]:
        return list(
            connection.execute(
                text(
                    "WITH RECURSIVE ancestry AS (SELECT scope_id,parent_scope_id "
                    "FROM metering.budget_scope WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND scope_id=:leaf "
                    "UNION ALL SELECT p.scope_id,p.parent_scope_id FROM metering.budget_scope p "
                    "JOIN ancestry a ON p.scope_id=a.parent_scope_id "
                    "WHERE p.environment_id=:environment_id "
                    "AND p.organization_id=:organization_id) "
                    "SELECT b.* FROM metering.budget_scope b "
                    "WHERE b.environment_id=:environment_id "
                    "AND b.organization_id=:organization_id AND b.scope_id IN "
                    "(SELECT scope_id FROM ancestry) ORDER BY b.scope_id FOR UPDATE OF b"
                ),
                {**scope.parameters(), "leaf": leaf_id},
            ).mappings()
        )

    def _current_budgets(
        self, connection: Connection, scope: RunScope, leaf_id: UUID, currency: str
    ) -> list[RowMapping]:
        budgets = self._budgets(connection, scope, leaf_id)
        if not budgets or leaf_id not in {row["scope_id"] for row in budgets}:
            raise ValueError("任务预算范围未配置")
        now: datetime = connection.execute(text("SELECT statement_timestamp()")).scalar_one()
        if any(
            row["state"] != "Active"
            or row["currency"] != currency
            or not row["valid_from"] <= now < row["valid_until"]
            for row in budgets
        ):
            raise ValueError("预算状态、币种或当前期限无效")
        return budgets

    def _account(self, connection: Connection, scope: RunScope) -> RowMapping:
        return (
            connection.execute(
                text(
                    "SELECT * FROM metering.run_account WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            )
            .mappings()
            .one()
        )

    def call(
        self, connection: Connection, scope: RunScope, call_id: UUID, *, lock_run: bool = False,
    ) -> RowMapping:
        if lock_run:
            self._run(connection, scope)
        else:
            set_scope(connection, scope)
        return (
            connection.execute(
                text(
                    "SELECT * FROM metering.model_call WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id AND call_id=:call_id"
                ),
                {**scope.parameters(), "call_id": call_id},
            )
            .mappings()
            .one()
        )

    def prepare(
        self, connection: Connection, scope: RunScope, request: CallPreparation
    ) -> RowMapping:
        run = self._run(connection, scope)
        if scope.run_id != request.run_id:
            raise PermissionError("模型调用超出当前任务范围")
        account = self._account(connection, scope)
        values = {**scope.parameters(), **request.model_dump(), "initiator_id": run["initiator_id"]}
        previous = (
            connection.execute(
                text(
                    "SELECT * FROM metering.model_call WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id "
                    "AND step_id=:step_id AND invocation_key=:invocation_key"
                ),
                values,
            )
            .mappings()
            .one_or_none()
        )
        if previous is not None:
            if previous["request_hash"] != request.request_hash:
                raise ValueError("原调用键已经绑定其他请求")
            return previous
        if request.original_call_id is not None:
            original = (
                connection.execute(
                    text(
                        "SELECT initiator_id,send_state,usage_state FROM metering.model_call "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND call_id=:original_call_id"
                    ),
                    values,
                )
                .mappings()
                .one()
            )
            if original["initiator_id"] != run["initiator_id"] or (
                original["send_state"] in {"Sending", "SendUnknown"}
                or original["usage_state"] == "Unknown"
            ):
                raise PermissionError("原调用范围或未结发送状态不允许关联重新发送")
        price = self.price(connection, scope, request.pricing_version)
        if price.currency != request.currency:
            raise ValueError("调用币种与固定计价版本不一致")
        budgets = self._current_budgets(
            connection, scope, account["budget_scope_id"], request.currency
        )
        for budget in budgets:
            BudgetBalance.model_validate(
                {field: budget[field] for field in BudgetBalance.model_fields}
            ).reserve(request.reservation_amount)
        connection.execute(
            text(
                "INSERT INTO metering.model_call(environment_id,organization_id,call_id,run_id,"
                "step_id,invocation_key,request_hash,original_call_id,initiator_id,executor_id,"
                "model_id,model_revision,model_version,pricing_version,trace_id,span_id,"
                "configuration,send_state,usage_state,native_unit,currency) "
                "VALUES(:environment_id,:organization_id,:call_id,:run_id,:step_id,:invocation_key,"
                ":request_hash,:original_call_id,:initiator_id,:executor_id,:model_id,:model_revision,"
                ":model_version,:pricing_version,:trace_id,:span_id,:configuration,'Prepared',"
                "'Pending',:native_unit,:currency)"
            ).bindparams(bindparam("configuration", type_=JSONB)),
            values,
        )
        for budget in budgets:
            reservation = {**values, "scope_id": budget["scope_id"]}
            connection.execute(
                text(
                    "UPDATE metering.budget_scope SET reserved_amount=reserved_amount"
                    "+:reservation_amount,version=version+1 WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND scope_id=:scope_id"
                ),
                reservation,
            )
            connection.execute(
                text(
                    "INSERT INTO metering.reservation(environment_id,organization_id,call_id,"
                    "scope_id,amount,status) VALUES(:environment_id,:organization_id,:call_id,"
                    ":scope_id,:reservation_amount,'Open')"
                ),
                reservation,
            )
        return self.call(connection, scope, request.call_id)

    def begin_send(self, connection: Connection, scope: RunScope, call_id: UUID) -> RowMapping:
        self._run(connection, scope)
        call = self.call(connection, scope, call_id)
        if call["send_state"] != "Prepared":
            raise ValueError("原调用已越过发送边界，只能查询原请求")
        account = self._account(connection, scope)
        for budget in self._current_budgets(
            connection, scope, account["budget_scope_id"], call["currency"]
        ):
            BudgetBalance.model_validate(
                {field: budget[field] for field in BudgetBalance.model_fields}
            ).reserve(Decimal(0))
        connection.execute(
            text(
                "UPDATE metering.model_call SET send_state='Sending',"
                "sending_at=statement_timestamp(),"
                "version=version+1 WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND call_id=:call_id"
            ),
            {**scope.parameters(), "call_id": call_id},
        )
        return self.call(connection, scope, call_id)

    def price(
        self, connection: Connection, scope: RunScope, pricing_version: UUID
    ) -> PriceDefinition:
        set_scope(connection, scope)
        definition = connection.execute(
            text(
                "SELECT definition FROM metering.pricing WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND pricing_version=:pricing"
            ),
            {**scope.parameters(), "pricing": pricing_version},
        ).scalar_one()
        return PriceDefinition.model_validate(definition)

    def mark_send_unknown(
        self, connection: Connection, scope: RunScope, call_id: UUID, expected_version: int
    ) -> RowMapping:
        self._run(connection, scope)
        changed = connection.execute(
            text(
                "UPDATE metering.model_call SET send_state='SendUnknown',usage_state='Unknown',"
                "version=version+1 WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND call_id=:call_id "
                "AND version=:version AND send_state='Sending' RETURNING call_id"
            ),
            {**scope.parameters(), "call_id": call_id, "version": expected_version},
        ).scalar_one_or_none()
        if changed is None:
            raise ValueError("原调用发送状态或版本已经变化")
        return self.call(connection, scope, call_id)

    def apply_evidence(
        self,
        connection: Connection,
        scope: RunScope,
        call_id: UUID,
        evidence: UsageEvidence,
        expected_usage_version: int,
    ) -> RowMapping:
        self._run(connection, scope)
        call = self.call(connection, scope, call_id)
        digest = parameter_digest(evidence.model_dump(mode="json"))
        values = {
            **scope.parameters(),
            "call_id": call_id,
            "source_key": evidence.source_key,
        }
        previous = connection.execute(
            text(
                "SELECT request_hash FROM metering.usage_record "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND call_id=:call_id AND source_key=:source_key"
            ),
            values,
        ).scalar_one_or_none()
        if previous is not None:
            if previous != digest:
                raise ValueError("原始计量来源已经绑定其他证据")
            return call
        if call["usage_version"] != expected_usage_version:
            raise ValueError("计量版本已经变化，需要读取当前原记录")
        if evidence.currency != call["currency"]:
            raise ValueError("账单币种与原调用不一致")
        if call["provider_request_id"] is not None and (
            evidence.provider_request_id != call["provider_request_id"]
        ):
            raise ValueError("计量证据对应其他供应商请求")
        if call["send_state"] == "Prepared" and evidence.send_state != "NotSent":
            raise ValueError("尚未取得发送资格的调用不能登记已发送证据")
        if call["send_state"] in {"Sent", "NotSent"} and (
            evidence.send_state != call["send_state"]
        ):
            raise ValueError("计量证据不能改写已确定的发送事实")
        if call["usage_state"] in {"Known", "Reconciled"} and (evidence.usage_state == "Unknown"):
            raise ValueError("计量证据不能将已取得的用量改写为未知")
        if call["usage_state"] == "Reconciled" and evidence.usage_state != "Reconciled":
            raise ValueError("已核对费用只能通过追加核对更正更新")
        actual = evidence.actual_amount
        if evidence.kind == "USAGE" and evidence.send_state == "Sent":
            price = self.price(connection, scope, call["pricing_version"])
            computed = price.amount(evidence.native_usage)
            if actual is not None and actual != computed:
                raise ValueError("实时费用与原生用量及固定计价版本不一致")
            actual = computed
        if (
            evidence.usage_state == "Reconciled"
            and evidence.kind != "BILL"
            and evidence.send_state != "NotSent"
        ):
            raise ValueError("费用核对需要独立账单或确定未发送依据")
        booked = evidence.settlement_amount if evidence.kind == "DECISION" else actual
        if booked is not None:
            booked = amount_adapter.validate_python(booked)
        old_booked = Decimal(0)
        if call["usage_version"] > 0:
            prior_document = connection.execute(
                text(
                    "SELECT document FROM metering.usage_record "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND call_id=:call_id AND correction_version=:version"
                ),
                {**values, "version": call["usage_version"]},
            ).scalar_one()
            old_booked = Decimal(prior_document["accounted_amount"])
        account = self._account(connection, scope)
        budgets = self._budgets(connection, scope, account["budget_scope_id"])
        reservations = (
            connection.execute(
                text(
                    "SELECT * FROM metering.reservation WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND call_id=:call_id "
                    "ORDER BY scope_id FOR UPDATE"
                ),
                values,
            )
            .mappings()
            .all()
        )
        if {row["scope_id"] for row in budgets} != {row["scope_id"] for row in reservations}:
            raise ValueError("原调用预占与完整父子预算范围不一致")
        if booked is not None:
            for reservation in reservations:
                released = reservation["amount"] if reservation["status"] == "Open" else Decimal(0)
                connection.execute(
                    text(
                        "UPDATE metering.budget_scope SET confirmed_amount=confirmed_amount+:delta,"
                        "reserved_amount=reserved_amount-:released,version=version+1 "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND scope_id=:scope_id"
                    ),
                    {
                        **values,
                        "scope_id": reservation["scope_id"],
                        "delta": booked - old_booked,
                        "released": released,
                    },
                )
                connection.execute(
                    text(
                        "UPDATE metering.reservation SET status=:status,version=version+1 "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND call_id=:call_id AND scope_id=:scope_id"
                    ),
                    {
                        **values,
                        "scope_id": reservation["scope_id"],
                        "status": "Released" if evidence.send_state == "NotSent" else "Settled",
                    },
                )
        record_id = uuid4()
        document = {
            "evidence": evidence.model_dump(mode="json"),
            "accounted_amount": str(booked if booked is not None else old_booked),
            "pricing_version": str(call["pricing_version"]),
            "calculated_actual_amount": str(actual) if actual is not None else None,
        }
        version = call["usage_version"] + 1
        connection.execute(
            text(
                "INSERT INTO metering.usage_record(environment_id,organization_id,record_id,"
                "call_id,source_key,correction_version,request_hash,kind,evidence_ref,actor_id,"
                "reason,document) VALUES(:environment_id,:organization_id,:record_id,:call_id,"
                ":source_key,:version,:digest,:kind,:evidence,:actor,:reason,:document)"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                **values,
                "record_id": record_id,
                "version": version,
                "digest": digest,
                "kind": evidence.kind,
                "evidence": evidence.evidence_ref,
                "actor": evidence.actor_id,
                "reason": evidence.reason,
                "document": document,
            },
        )
        connection.execute(
            text(
                "UPDATE metering.model_call SET provider_request_id=:provider,send_state=:send,"
                "usage_state=:usage,input_units=:input,output_units=:output,actual_amount=:actual,"
                "raw_usage_ref=:record_id,usage_version=:version,version=version+1 "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id AND call_id=:call_id"
            ),
            {
                **values,
                "provider": evidence.provider_request_id,
                "send": evidence.send_state,
                "usage": evidence.usage_state,
                "input": evidence.input_units,
                "output": evidence.output_units,
                "actual": actual,
                "record_id": record_id,
                "version": version,
            },
        )
        return self.call(connection, scope, call_id)
