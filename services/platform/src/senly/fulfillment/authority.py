from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.identity.models import TrustedExecutionContext


class AuthorityFailure(LookupError):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class AuthorityCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    detail: str
    passed: bool


@dataclass(frozen=True)
class AuthoritySnapshot:
    case_id: UUID
    case_number: str
    sku: str
    product_name: str
    store_id: str
    store_name: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    approval_id: UUID
    approval_number: str
    approval_status: str
    approval_decided_at: datetime
    approval_valid_until: datetime
    approval_parameter_digest: str
    approver_id: UUID
    approver_name: str
    current_stock: Decimal
    stock_unit: str
    stock_source_version: str
    stock_as_of: datetime
    recommendation_id: UUID
    recommendation_revision: int
    checks: tuple[AuthorityCheck, ...]
    can_submit: bool


class SubmissionAuthority(Protocol):
    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        case_number: str,
        *,
        for_update: bool = False,
    ) -> AuthoritySnapshot: ...


class OperationsSubmissionAuthority:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        case_number: str,
        *,
        for_update: bool = False,
    ) -> AuthoritySnapshot:
        scope = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
            "case_number": case_number,
        }
        condition = ""
        if for_update:
            approval_id = connection.scalar(
                text("SELECT operations.lock_fulfillment_approval(:case_number)"),
                {"case_number": case_number},
            )
            if approval_id is None:
                raise AuthorityFailure(404, "APPROVAL_UNAVAILABLE", "当前范围没有对应审批记录")
            scope["approval_id"] = str(approval_id)
            condition = "AND a.approval_id=:approval_id "
        row = (
            connection.execute(
                text(
                    "SELECT c.case_id,c.case_number,c.sku,c.product_name,c.store_id,"
                    "c.store_name,"
                    "c.current_stock,c.unit AS case_unit,c.unit_price,"
                    "c.source_version AS stock_version,"
                    "c.data_as_of,c.status AS case_status,"
                    "a.approval_id,a.approval_number,a.status AS approval_status,"
                    "a.quantity AS approval_quantity,a.unit AS approval_unit,"
                    "a.amount AS approval_amount,"
                    "a.approver_id,a.approver_name,a.valid_until,a.parameter_digest,"
                    "COALESCE(a.decided_at,a.submitted_at) AS decided_at,"
                    "r.recommendation_id,r.revision,r.snapshot_version,"
                    "r.status AS recommendation_status,"
                    "r.quantity AS recommendation_quantity,r.unit AS recommendation_unit "
                    "FROM operations.inventory_exception c "
                    "JOIN operations.approval_application a "
                    "ON a.environment_id=c.environment_id AND a.organization_id=c.organization_id "
                    "AND a.case_id=c.case_id "
                    "LEFT JOIN operations.inventory_recommendation r "
                    "ON r.environment_id=a.environment_id AND r.organization_id=a.organization_id "
                    "AND r.recommendation_id=a.recommendation_id "
                    "AND r.revision=a.recommendation_revision "
                    "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                    "AND c.case_number=:case_number "
                    + condition
                    + "ORDER BY a.submitted_at DESC,a.approval_id DESC LIMIT 1"
                ),
                scope,
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AuthorityFailure(404, "APPROVAL_UNAVAILABLE", "当前范围没有对应审批记录")
        now = datetime.now(UTC)
        valid_until = _utc(row["valid_until"])
        decided_at = _utc(row["decided_at"])
        recommendation_status = str(row["recommendation_status"] or "")
        status = str(row["approval_status"])
        quantity = Decimal(str(row["approval_quantity"]))
        unit = str(row["approval_unit"])
        recommendation_quantity = (
            Decimal(str(row["recommendation_quantity"]))
            if row["recommendation_quantity"] is not None
            else None
        )
        recommendation_unit = (
            str(row["recommendation_unit"]) if row["recommendation_unit"] is not None else None
        )
        stock_version = str(row["stock_version"])
        snapshot_version = str(row["snapshot_version"] or "")
        case_status = str(row["case_status"])
        current_stock = Decimal(str(row["current_stock"]))
        checks = (
            AuthorityCheck(
                name="审批状态",
                detail="原审批已批准" if status == "Approved" else f"原审批当前状态为 {status}",
                passed=status == "Approved",
            ),
            AuthorityCheck(
                name="审批有效期",
                detail=(
                    f"有效期至 {valid_until.isoformat()}"
                    if valid_until > now
                    else f"审批已于 {valid_until.isoformat()} 过期"
                ),
                passed=valid_until > now,
            ),
            AuthorityCheck(
                name="建议状态",
                detail=(
                    "处置建议已确认"
                    if recommendation_status == "Confirmed"
                    else f"处置建议当前状态为 {recommendation_status or '缺失'}"
                ),
                passed=recommendation_status == "Confirmed",
            ),
            AuthorityCheck(
                name="参数一致性",
                detail=(
                    f"批准数量 {quantity} {unit}，建议数量 "
                    f"{recommendation_quantity} {recommendation_unit}"
                    if recommendation_quantity is not None
                    else "缺少对应建议版本"
                ),
                passed=recommendation_quantity == quantity and recommendation_unit == unit,
            ),
            AuthorityCheck(
                name="库存来源版本",
                detail=(
                    f"来源版本 {stock_version} 与建议快照 {snapshot_version} 一致"
                    if stock_version == snapshot_version
                    else f"来源版本 {stock_version} 与建议快照 {snapshot_version or '缺失'} 不一致"
                ),
                passed=bool(snapshot_version) and stock_version == snapshot_version,
            ),
            AuthorityCheck(
                name="可用库存",
                detail=f"当前可用库存 {current_stock} {unit}",
                passed=current_stock > 0,
            ),
            AuthorityCheck(
                name="业务对象状态",
                detail=(
                    "当前业务对象允许继续提交"
                    if case_status not in {"Completed", "Cancelled"}
                    else f"当前业务对象状态为 {case_status}，不能继续提交"
                ),
                passed=case_status not in {"Completed", "Cancelled"},
            ),
        )
        return AuthoritySnapshot(
            case_id=_uuid(row["case_id"]),
            case_number=str(row["case_number"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            quantity=quantity,
            unit=unit,
            unit_price=Decimal(str(row["unit_price"])),
            amount=Decimal(str(row["approval_amount"])),
            approval_id=_uuid(row["approval_id"]),
            approval_number=str(row["approval_number"]),
            approval_status=status,
            approval_decided_at=decided_at,
            approval_valid_until=valid_until,
            approval_parameter_digest=str(row["parameter_digest"]),
            approver_id=_uuid(row["approver_id"]),
            approver_name=str(row["approver_name"]),
            current_stock=current_stock,
            stock_unit=str(row["case_unit"]),
            stock_source_version=stock_version,
            stock_as_of=_utc(row["data_as_of"]),
            recommendation_id=_uuid(row["recommendation_id"]),
            recommendation_revision=int(row["revision"]),
            checks=checks,
            can_submit=all(check.passed for check in checks),
        )


class RunStateView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution_state: str
    execution_version: str
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None


class RunStateReader(Protocol):
    def read(
        self, connection: Connection, context: TrustedExecutionContext, run_ref: str
    ) -> RunStateView | None: ...


class DatabaseRunStateReader:
    def read(
        self, connection: Connection, context: TrustedExecutionContext, run_ref: str
    ) -> RunStateView | None:
        try:
            run_id = UUID(run_ref)
        except ValueError:
            return None
        row = (
            connection.execute(
                text(
                    "SELECT status,version,created_at,finished_at FROM runtime.run "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND run_id=:run_id"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                    "run_id": run_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        return RunStateView(
            execution_state=str(row["status"]),
            execution_version=str(row["version"]),
            started_at=_utc(row["created_at"]),
            finished_at=None if row["finished_at"] is None else _utc(row["finished_at"]),
        )


def _uuid(value: Any) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


def _utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("时间字段类型无效")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
