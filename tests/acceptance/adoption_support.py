import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime
from senly.adoption.api import install_adoption
from senly.adoption.models import AdoptionFailure
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")


class SimulatedRetentionPolicy:
    def __init__(
        self,
        environment_id: UUID,
        organization_id: UUID,
        retention_policy_id: UUID,
    ) -> None:
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.retention_policy_id = retention_policy_id
        self.source_ref = "SIMULATED-FR33-policy"
        self.valid_from: AwareDatetime = datetime.now(UTC) - timedelta(days=1)
        self.valid_until: AwareDatetime = datetime.now(UTC) + timedelta(days=1)


class SimulatedRetentionPolicySource:
    def __init__(self, policies: tuple[SimulatedRetentionPolicy, ...]) -> None:
        self.policies = policies

    def current(self, context: TrustedExecutionContext) -> SimulatedRetentionPolicy:
        for policy in self.policies:
            if (
                policy.environment_id == context.environment_id
                and policy.organization_id == context.organization_id
            ):
                return policy
        raise AdoptionFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前范围没有保留政策")


class AdoptionEnvironment:
    def __init__(
        self,
        engine: Engine,
        client: TestClient,
        environment_id: UUID,
        organization_id: UUID,
        policy_id: UUID,
    ) -> None:
        self.engine = engine
        self.client = client
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.policy_id = policy_id

    def headers(
        self,
        actor: UUID,
        grants: set[str],
        *,
        key: str | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result

    def count_audit(self, event_type: str) -> int:
        scope = {
            "environment": str(self.environment_id),
            "organization": str(self.organization_id),
        }
        with self.engine.connect() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                scope,
            )
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM governance.audit_event "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND event_type=:event"
                    ),
                    {**scope, "event": event_type},
                ).scalar_one()
            )


def build_environment() -> AdoptionEnvironment:
    import os

    url = os.environ["SENLY_ADOPTION_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    policy = SimulatedRetentionPolicy(
        environment_id, organization_id, uuid4()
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
            raise AdoptionFailure(403, "ADOPTION_SCOPE_DENIED", "当前主体没有该动作授权")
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
            purpose="SIMULATED-FR33",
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

    install_adoption(
        app,
        engine=engine,
        audit=AuditStore(schemas),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
    )
    client = TestClient(app, base_url="https://localhost")
    return AdoptionEnvironment(
        engine, client, environment_id, organization_id, policy.retention_policy_id
    )


def cohort_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "name": "广东运营中心经营日报采用队列",
        "scope_ref": str(uuid4()),
        "use_case_id": None,
        "start_at": "2026-11-01T00:00:00Z",
        "end_at": "2026-11-07T23:59:59Z",
        "task_set_snapshot_ref": str(uuid4()),
        "eligibility_rule_version": str(uuid4()),
        "baseline_ref": None,
        "comparison_ref": None,
        "measurement_policy_ref": str(uuid4()),
    }
    document.update(changes)
    return document


def task_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "expected_version": "1",
        "business_key": "BIZ-202611-0001",
        "source_task_ref": "RUN-1107-0842",
        "run_id": str(uuid4()),
        "eligible": True,
        "entered_ai": True,
        "adoption": "ORIGINAL",
        "business_complete": True,
        "quality_accepted": True,
        "reason": "员工确认使用当前结果",
        "evidence_refs": ["EVI-ADOPT-0001"],
        "occurred_at": "2026-11-07T10:24:00Z",
        "supersedes_record_id": None,
    }
    document.update(changes)
    return document


def check_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "expected_version": "1",
        "snapshot_ref": str(uuid4()),
        "decision": "CONFIRM",
        "reason": "已核对当前队列与口径",
        "evidence_refs": ["EVI-CHECK-0001"],
    }
    document.update(changes)
    return document


def value_record_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "task_cohort_id": str(uuid4()),
        "scope_ref": str(uuid4()),
        "start_at": "2026-11-01T00:00:00Z",
        "end_at": "2026-11-07T23:59:59Z",
        "measurement_policy_ref": str(uuid4()),
        "baseline_ref": str(uuid4()),
        "comparison_ref": str(uuid4()),
        "full_time_ref": str(uuid4()),
        "cost_ref": str(uuid4()),
        "cash_benefit_ref": None,
        "released_hours_ref": None,
        "working_capital_ref": None,
        "incremental_revenue_ref": None,
        "profit_contribution_ref": None,
        "allocation_policy_ref": str(uuid4()),
        "attribution_limits": "仅覆盖广东 128 家门店，其他区域不适用",
        "measurement_kind": "ACTUAL",
        "assumptions_ref": None,
    }
    document.update(changes)
    return document


def support_definition_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "category": "CONTENT",
        "description": "经营日报口径与门店记录不一致",
        "scope_ref": str(uuid4()),
        "run_id": None,
        "device_id": None,
        "task_cohort_id": None,
        "evidence_permission_ref": None,
        "contact_ref": str(uuid4()),
    }
    document.update(changes)
    return document


def support_record_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "expected_version": "1",
        "owner_id": str(uuid4()),
        "asset_version_ref": str(uuid4()),
        "resolution_ref": str(uuid4()),
        "support_effort_ref": str(uuid4()),
        "notification_ref": str(uuid4()),
        "evidence_refs": ["EVI-SUPPORT-0001"],
    }
    document.update(changes)
    return document


def support_verify_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "expected_version": "1",
        "run_id": str(uuid4()),
        "independent_operation_ref": str(uuid4()),
        "business_receipt_ref": None,
        "decision": "PASSED",
        "evidence_refs": ["EVI-VERIFY-0001"],
    }
    document.update(changes)
    return document


def expansion_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "scene_id": None,
        "new_scope": "广西运营中心",
        "differences": "区域指标映射与门店层级差异",
        "tests_and_receivers": "新增 32 家门店测试，接收岗位为广西运营主管",
        "budget": "2000.00",
        "evidence_refs": ["EVI-EXPAND-0001"],
        "reason": "复用广东经营日报能力，扩展至广西",
        "decision": "APPROVE_AFTER_VERIFICATION",
        "confirmed": True,
    }
    document.update(changes)
    return document
