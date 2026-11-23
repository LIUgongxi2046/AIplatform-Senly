import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.opportunities.api import install_opportunities
from senly.opportunities.service import (
    ExitAuthorityResult,
    OpportunityFailure,
    ReadinessSnapshot,
)
from senly.runtime.results import RunScope, set_scope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")


class SimulatedReadinessReader:
    def __init__(self) -> None:
        self.decisions: dict[UUID, ReadinessSnapshot] = {}

    def approve(self, readiness_ref: UUID) -> None:
        self.decisions[readiness_ref] = ReadinessSnapshot("APPROVED")

    def __call__(
        self, context: object, readiness_ref: UUID, revision: str | None
    ) -> ReadinessSnapshot | None:
        del context, revision
        return self.decisions.get(readiness_ref)


class SimulatedExitAuthority:
    def __init__(self) -> None:
        self.stop_completed = True
        self.open_items_received = True
        self.calls = 0

    def __call__(
        self, context: object, stop_result_ref: UUID, receipt_ref: UUID
    ) -> ExitAuthorityResult:
        del context, stop_result_ref, receipt_ref
        self.calls += 1
        return ExitAuthorityResult(
            self.stop_completed, self.open_items_received
        )


class OpportunityEnvironment:
    def __init__(
        self,
        engine: Engine,
        client: TestClient,
        environment_id: UUID,
        organization_id: UUID,
        policy_id: UUID,
        readiness: SimulatedReadinessReader,
        exit_authority: SimulatedExitAuthority,
    ) -> None:
        self.engine = engine
        self.client = client
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.policy_id = policy_id
        self.readiness = readiness
        self.exit_authority = exit_authority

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
            set_scope(connection, RunScope(self.environment_id, self.organization_id, UUID(int=0)))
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
            set_scope(connection, RunScope(self.environment_id, self.organization_id, UUID(int=0)))
            return int(
                connection.execute(
                    text(
                        f"SELECT count(*) FROM opportunities.{table} "
                        "WHERE environment_id=:environment"
                    ),
                    {"environment": str(self.environment_id)},
                ).scalar_one()
            )


def build_environment() -> OpportunityEnvironment:
    import os

    url = os.environ["SENLY_OPPORTUNITIES_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR26-policy",
        valid_from=datetime.now(UTC) - timedelta(days=1),
        valid_until=datetime.now(UTC) + timedelta(days=1),
    )
    documents = {
        path.name: json.loads(path.read_text())
        for path in (ROOT / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    schemas = SchemaRegistry(
        documents["governance.schema.json"],
        [document for name, document in documents.items() if name != "governance.schema.json"],
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    names = {EMPLOYEE: "SIMULATED员工", MANAGER: "SIMULATED管理", OTHER: "SIMULATED其他"}
    readiness = SimulatedReadinessReader()
    exit_authority = SimulatedExitAuthority()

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
            raise OpportunityFailure(403, "OPPORTUNITY_SCOPE_DENIED", "当前主体没有该动作授权")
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
            purpose="SIMULATED-FR26",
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

    install_opportunities(
        app,
        engine=engine,
        audit=AuditStore(schemas),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        display_name=lambda identity: names.get(identity.principal_id, str(identity.principal_id)),
        principal_name=names.get,
        readiness_reader=readiness,
        exit_authority=exit_authority,
        ensure_tables=os.environ.get("SENLY_FR26_SCHEMA_MIGRATED") != "1",
    )
    client = TestClient(app, base_url="https://localhost")
    return OpportunityEnvironment(
        engine,
        client,
        environment_id,
        organization_id,
        policy.retention_policy_id,
        readiness,
        exit_authority,
    )


def request_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "title": "会员拆单物流解释",
        "system": "CRM 工单侧栏",
        "scope": "线上订单客服组",
        "goal": "回复时区分订单、包裹、已签收与待回执状态。",
        "acceptance": "需补充 5 份跨仓拆单样例和渠道回复确认人。",
        "due_date": "2026-11-12",
        "department": "运营管理中心",
        "attachments": ["业务流程与异常清单-v1.1.xlsx"],
        "criteria": [
            "正常与异常样例符合业务口径",
            "输出可追溯到对应资料和版本",
            "权限、未知回执与人工处理符合约定",
            "接收岗位与使用说明已确认",
        ],
        "intent": "submit",
    }
    document.update(changes)
    return document


def scene_payload(readiness: UUID | None, value: UUID | None) -> dict[str, Any]:
    return {
        "title": "门店经营日报",
        "domain": "经营分析",
        "owner_id": str(MANAGER),
        "system": "BI 经营看板",
        "scope": "广东 128 家门店",
        "objective": "日报数据与结算记录一致，异常项有责任人。",
        "readiness_ref": None if readiness is None else str(readiness),
        "readiness_revision": None if readiness is None else "4",
        "value_record_ref": None if value is None else str(value),
        "evidence_refs": ["EVI-REPORT-v1.2"],
        "dependencies": ["销售指标 v1.6", "门店对象 v2.1"],
        "criteria": [
            {
                "condition": "日报数据与结算一致",
                "registered": "118 / 120 通过",
                "pending": "2 项跨日退款待复核",
            }
        ],
        "budget": "4000.00",
        "published_version": "v2.4.1",
    }
