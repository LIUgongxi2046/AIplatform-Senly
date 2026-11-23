import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.fulfillment.api import install_fulfillment
from senly.fulfillment.authority import (
    DatabaseRunStateReader,
    OperationsSubmissionAuthority,
)
from senly.fulfillment.service import FulfillmentFailure
from senly.fulfillment.source import (
    SourceFailure,
    SourceIntent,
    SourceLookup,
    SourceSubmission,
)
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import (
    RetentionPolicy,
    SimulatedRetentionPolicySource,
)
from sqlalchemy import text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from tests.acceptance.operations_support import (
    CASE_IDS,
    EMPLOYEE,
    MANAGER,
    OperationsEnvironment,
    approval_payload,
    build_environment,
    recommendation_patch,
    schemas,
)

OPERATIONS_GRANTS = {
    "inventory.sync",
    "inventory.read",
    "inventory.recommendation.write",
    "inventory.recommendation.read",
    "inventory.approval.create",
    "inventory.approval.read",
    "inventory.approval.decide",
    "inventory.approval.cancel",
}
FULFILLMENT_GRANTS = {
    "fulfillment.submission.read",
    "fulfillment.submission.submit",
    "fulfillment.submission.query",
    "fulfillment.record.read",
    "fulfillment.record.create",
    "fulfillment.record.ingest",
    "fulfillment.record.receive",
    "fulfillment.difference.create",
    "fulfillment.partial.read",
    "fulfillment.partial.record",
    "fulfillment.acceptance.read",
    "fulfillment.acceptance.confirm",
    "fulfillment.duplicate.read",
    "fulfillment.duplicate.check",
}

NAMES = {
    EMPLOYEE: "SIMULATED员工",
    MANAGER: "SIMULATED管理",
}


@dataclass(frozen=True)
class SimulatedDocument:
    document_number: str
    state: str
    source_event_id: str
    detail: str
    received_at: datetime
    parameter_digest: str

    def receipt(self) -> SourceSubmission:
        return SourceSubmission(
            accepted=True,
            document_number=self.document_number,
            state=self.state,
            source_event_id=self.source_event_id,
            received_at=self.received_at,
            detail=self.detail,
            rejection_code=None,
            source_system="SIMULATED-ERP",
        )


class SimulatedDocumentSource:
    """SIMULATED ERP：实现原业务键幂等、原结果查询与未知写入边界。"""

    def __init__(self) -> None:
        self.documents: dict[str, SimulatedDocument] = {}
        self.unknown: dict[str, SourceIntent] = {}
        self.fail_unknown = False
        self.resolve_unknown = False
        self.reject = False
        self.submit_calls = 0
        self.query_calls = 0
        self.submit_started = Event()
        self.release_submit = Event()
        self.release_submit.set()
        self.query_started = Event()
        self.release_query = Event()
        self.release_query.set()

    def submit(
        self, context: TrustedExecutionContext, intent: SourceIntent
    ) -> SourceSubmission:
        del context
        self.submit_calls += 1
        self.submit_started.set()
        if not self.release_submit.wait(timeout=75):
            raise SourceFailure(503, "SOURCE_TIMEOUT", "等待原系统回执超时", unknown=True)
        key = intent.idempotency_key
        if key in self.documents:
            document = self.documents[key]
            if document.parameter_digest != intent.parameter_digest:
                raise SourceFailure(409, "SOURCE_PARAMETER_CONFLICT", "原业务键已有不同参数")
            return document.receipt()
        if self.fail_unknown:
            self.unknown[key] = intent
            if self.resolve_unknown:
                suffix = intent.request_number.removeprefix("REQ-")
                self.documents[key] = SimulatedDocument(
                    document_number=f"DO-{suffix}",
                    state="PendingOutbound",
                    source_event_id=f"EVT-{suffix}",
                    detail="原系统已接收，等待出库",
                    received_at=datetime.now(UTC),
                    parameter_digest=intent.parameter_digest,
                )
            raise SourceFailure(503, "SOURCE_TIMEOUT", "原系统写入超时", unknown=True)
        if self.reject:
            return SourceSubmission(
                accepted=False,
                document_number=None,
                state=None,
                source_event_id=None,
                received_at=datetime.now(UTC),
                detail="当前可用库存不足，原系统拒绝接收",
                rejection_code="INVENTORY_INSUFFICIENT",
                source_system="SIMULATED-ERP",
            )
        suffix = intent.request_number.removeprefix("REQ-")
        document = SimulatedDocument(
            document_number=f"DO-{suffix}",
            state="PendingOutbound",
            source_event_id=f"EVT-{suffix}",
            detail="单据已创建，等待出库",
            received_at=datetime.now(UTC),
            parameter_digest=intent.parameter_digest,
        )
        self.documents[key] = document
        return document.receipt()

    def query(
        self, context: TrustedExecutionContext, idempotency_key: str
    ) -> SourceLookup:
        del context
        self.query_calls += 1
        self.query_started.set()
        if not self.release_query.wait(timeout=30):
            raise SourceFailure(503, "SOURCE_QUERY_TIMEOUT", "原请求查询超时")
        document = self.documents.get(idempotency_key)
        if document is None and self.resolve_unknown and idempotency_key in self.unknown:
            intent = self.unknown[idempotency_key]
            suffix = idempotency_key.rsplit("-", 1)[-1]
            document = SimulatedDocument(
                document_number=f"DO-QUERY-{suffix}",
                state="PendingOutbound",
                source_event_id=f"EVT-QUERY-{suffix}",
                detail="原请求查询返回已创建单据",
                received_at=datetime.now(UTC),
                parameter_digest=intent.parameter_digest,
            )
            document = self.documents.setdefault(idempotency_key, document)
        if document is None:
            return SourceLookup(
                idempotency_key=idempotency_key,
                parameter_digest=None,
                receipt=None,
                detail="原请求仍未返回确定回执",
            )
        return SourceLookup(
            idempotency_key=idempotency_key,
            parameter_digest=document.parameter_digest,
            receipt=document.receipt(),
            detail=document.detail,
        )


@dataclass
class FulfillmentEnvironment:
    engine: Engine
    operations: OperationsEnvironment
    client: TestClient
    environment_id: UUID
    organization_id: UUID
    policy_id: UUID
    source: SimulatedDocumentSource

    def headers(
        self,
        actor: UUID,
        grants: set[str],
        *,
        key: str | None = None,
        version: str | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        if version is not None:
            result["If-Match"] = f'"{version}"'
        return result

    def count_audit(self, event_type: str) -> int:
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM governance.audit_event "
                        "WHERE environment_id=:environment AND event_type=:event"
                    ),
                    {"environment": str(self.environment_id), "event": event_type},
                ).scalar_one()
            )

    def table_count(self, table: str) -> int:
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    text(
                        f"SELECT count(*) FROM fulfillment.{table} "
                        "WHERE environment_id=:environment"
                    ),
                    {"environment": str(self.environment_id)},
                ).scalar_one()
            )


def build_fulfillment_environment() -> FulfillmentEnvironment:
    url = os.environ["SENLY_FULFILLMENT_DATABASE_URL"]
    os.environ.setdefault("SENLY_OPERATIONS_DATABASE_URL", url)
    operations = build_environment()
    engine = operations.engine
    environment_id = operations.environment_id
    organization_id = operations.organization_id
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FULFILLMENT-policy",
        valid_from=datetime.now(UTC) - timedelta(days=1),
        valid_until=datetime.now(UTC) + timedelta(days=1),
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    def authorize(
        request: Request,
        resource: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del credentials
        actor = UUID(request.headers["X-Test-Actor"])
        grants = set(request.headers.get("X-Test-Grants", "").split(","))
        if action not in grants:
            raise FulfillmentFailure(403, "FULFILLMENT_SCOPE_DENIED", "当前主体没有该动作授权")
        now = datetime.now(UTC)
        identity = AuthenticatedIdentity(
            principal_id=actor,
            issuer="urn:senly:simulated",
            subject=str(actor),
            client_id="simulated-web",
            transport="SESSION",
            issued_at=now,
            expires_at=now + timedelta(hours=1),
            token_id=None,
            session_digest=None,
        )
        context = TrustedExecutionContext(
            environment_id=environment_id,
            organization_id=organization_id,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-FULFILLMENT",
            initiator_id=actor,
            executor_id=actor,
            department_id=None,
            responsible_employee_id=None,
            cost_center_id=None,
            budget_scope_id=None,
            delegation_id=None,
            delegation_approval_ref=None,
            grant_id=uuid4(),
            approval_ref=uuid4(),
            policy_version="1",
            initiator_policy_version="1",
            checked_at=now,
        )
        return identity, context

    source = SimulatedDocumentSource()
    install_fulfillment(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authority=OperationsSubmissionAuthority(engine),
        source=source,
        run_states=DatabaseRunStateReader(),
        authorize=authorize,
        display_name=lambda identity: NAMES.get(identity.principal_id, str(identity.principal_id)),
        principal_name=NAMES.get,
        ensure_tables=True,
    )
    client = TestClient(app, base_url="https://localhost")
    return FulfillmentEnvironment(
        engine,
        operations,
        client,
        environment_id,
        organization_id,
        policy.retention_policy_id,
        source,
    )


def prepare_approved_approval(
    environment: FulfillmentEnvironment,
    *,
    quantity: str = "56",
) -> dict[str, Any]:
    operations = environment.operations
    synced = operations.client.post(
        "/api/v1/inventory/exceptions/sync",
        headers=operations.headers(MANAGER, OPERATIONS_GRANTS),
    )
    assert synced.status_code == 200, synced.text
    created = operations.client.post(
        f"/api/v1/inventory/exceptions/{CASE_IDS['INV-0248']}/recommendations",
        json={"reason": "按当前库存快照计算"},
        headers=operations.headers(EMPLOYEE, OPERATIONS_GRANTS, key="recommend"),
    )
    assert created.status_code == 201, created.text
    recommendation = created.json()
    confirmed = operations.client.patch(
        f"/api/v1/inventory/recommendations/{recommendation['recommendation_id']}",
        json=recommendation_patch(quantity=quantity),
        headers=operations.headers(
            EMPLOYEE,
            OPERATIONS_GRANTS,
            key="confirm",
            version=str(recommendation["version"]),
        ),
    )
    assert confirmed.status_code == 200, confirmed.text
    approval = operations.client.post(
        "/api/v1/inventory/approvals",
        json=approval_payload(
            str(confirmed.json()["recommendation_id"]),
            str(confirmed.json()["version"]),
            valid_until="2027-12-08T10:00:00Z",
        ),
        headers=operations.headers(EMPLOYEE, OPERATIONS_GRANTS, key="approval-1"),
    )
    assert approval.status_code == 201, approval.text
    decided = operations.client.post(
        f"/api/v1/inventory/approvals/{approval.json()['approval_id']}/decisions",
        json={
            "decision": "approve",
            "reason": "核对批准数量、金额与有效期后决定",
            "authority_ref": "AUTH-1107-0248",
        },
        headers=operations.headers(
            MANAGER,
            OPERATIONS_GRANTS,
            key="decide-1",
            version=str(approval.json()["version"]),
        ),
    )
    assert decided.status_code == 200, decided.text
    return decided.json()


def submission_payload(
    approval: dict[str, Any],
    *,
    case_number: str = "INV-0248",
    **changes: object,
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "case_number": case_number,
        "approval_id": str(approval["approval_id"]),
        "approval_parameter_digest": str(approval["parameter_digest"]),
        "reason": "核对审批参数、当前库存与权限后提交",
        "verified": True,
        "run_ref": "RUN-1107-0841",
    }
    document.update(changes)
    return document


def submit_document(
    environment: FulfillmentEnvironment,
    approval: dict[str, Any],
    *,
    key: str = "submit-1",
    case_number: str = "INV-0248",
    **changes: object,
) -> dict[str, Any]:
    response = environment.client.post(
        "/api/v1/fulfillment/submissions",
        json=submission_payload(approval, case_number=case_number, **changes),
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def register_fulfillment(
    environment: FulfillmentEnvironment,
    request: dict[str, Any],
    *,
    key: str = "fulfillment-1",
    warehouse: str = "广州中心仓",
    **changes: object,
) -> dict[str, Any]:
    document = request["document"]
    assert document is not None
    payload: dict[str, Any] = {
        "document_number": document["document_number"],
        "warehouse": warehouse,
        "ordered_quantity": request["quantity"],
        "expected_arrival": "2026-11-18T10:00:00Z",
        "responsible_id": str(MANAGER),
        "responsible_name": "SIMULATED管理",
        "source_system": "SIMULATED-WMS",
    }
    payload.update(changes)
    response = environment.client.post(
        "/api/v1/fulfillment/fulfillments",
        json=payload,
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()
