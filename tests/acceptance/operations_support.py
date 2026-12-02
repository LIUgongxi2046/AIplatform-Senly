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
from senly.operations import store
from senly.operations.api import install_operations
from senly.operations.service import OperationsFailure
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from deploy.simulation_operations_support import AS_OF as AS_OF
from deploy.simulation_operations_support import CASE_IDS as CASE_IDS
from deploy.simulation_operations_support import EMPLOYEE as EMPLOYEE
from deploy.simulation_operations_support import MANAGER as MANAGER
from deploy.simulation_operations_support import OTHER as OTHER
from deploy.simulation_operations_support import STORE_A as STORE_A
from deploy.simulation_operations_support import STORE_B as STORE_B
from deploy.simulation_operations_support import STORE_C as STORE_C
from deploy.simulation_operations_support import STORE_D as STORE_D
from deploy.simulation_operations_support import (
    SimulatedApprovalAuthority as SimulatedApprovalAuthority,
)
from deploy.simulation_operations_support import (
    SimulatedInventorySource as SimulatedInventorySource,
)
from deploy.simulation_operations_support import (
    SimulatedMetricSource as SimulatedMetricSource,
)
from deploy.simulation_operations_support import (
    approval_payload as approval_payload,
)
from deploy.simulation_operations_support import (
    inventory_fact as inventory_fact,
)
from deploy.simulation_operations_support import (
    recommendation_patch as recommendation_patch,
)

ROOT = Path(__file__).resolve().parents[2]
_schemas_cache: SchemaRegistry | None = None


def schemas() -> SchemaRegistry:
    global _schemas_cache
    if _schemas_cache is None:
        documents = {
            path.name: json.loads(path.read_text())
            for path in (ROOT / "design/lld").glob("*.schema.json")
            if path.name != "sample.schema.json"
        }
        _schemas_cache = SchemaRegistry(
            documents["governance.schema.json"],
            [
                document
                for name, document in documents.items()
                if name != "governance.schema.json"
            ],
        )
    return _schemas_cache


class OperationsEnvironment:
    def __init__(
        self,
        engine: Engine,
        client: TestClient,
        environment_id: UUID,
        organization_id: UUID,
        policy_id: UUID,
        metrics: SimulatedMetricSource,
        inventory: SimulatedInventorySource,
        authority: SimulatedApprovalAuthority,
    ) -> None:
        self.engine = engine
        self.client = client
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.policy_id = policy_id
        self.metrics = metrics
        self.inventory = inventory
        self.authority = authority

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
                        f"SELECT count(*) FROM operations.{table} "
                        "WHERE environment_id=:environment"
                    ),
                    {"environment": str(self.environment_id)},
                ).scalar_one()
            )

    def expire(self, approval_id: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE operations.approval_application "
                    "SET valid_until=:expires WHERE approval_id=:approval"
                ),
                {
                    "expires": datetime.now(UTC) - timedelta(minutes=1),
                    "approval": approval_id,
                },
            )


def build_environment() -> OperationsEnvironment:
    import os

    url = os.environ["SENLY_OPERATIONS_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    store.ensure_schema(engine)
    environment_id = uuid4()
    organization_id = uuid4()
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-OPERATIONS-policy",
        valid_from=datetime.now(UTC) - timedelta(days=1),
        valid_until=datetime.now(UTC) + timedelta(days=1),
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    names = {
        EMPLOYEE: "SIMULATED员工",
        MANAGER: "SIMULATED管理",
        OTHER: "SIMULATED其他",
    }
    metrics = SimulatedMetricSource()
    inventory = SimulatedInventorySource()
    authority = SimulatedApprovalAuthority()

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
            raise OperationsFailure(403, "OPERATIONS_SCOPE_DENIED", "当前主体没有该动作授权")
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
            purpose="SIMULATED-OPERATIONS",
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

    def simulate_metric_explain(
        context: TrustedExecutionContext, report_context: dict[str, Any]
    ) -> dict[str, Any]:
        del context
        return {
            "summary": (
                f"SIMULATED 指标解读：{report_context['metric_name']}"
                f"（{report_context['metric_version']}）当前值 {report_context['value']}"
                f"{report_context['unit']}"
            ),
            "drivers": ["天河区域门店客单稳步回升", "禅城店退款波动需核查"],
            "recommended_actions": ["对佛山禅城祖庙店发起库存与退款核对事项"],
            "model_version": "simulated-cp01-explainer",
            "model_call_id": "call-sim-metric-001",
            "provider_request_id": "req-sim-metric-001",
        }

    install_operations(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        metric_source=metrics,
        inventory_source=inventory,
        approval_authority=authority,
        authorize=authorize,
        display_name=lambda identity: names.get(identity.principal_id, str(identity.principal_id)),
        principal_name=names.get,
        metric_explainer=simulate_metric_explain,
        ensure_tables=True,
    )
    client = TestClient(app, base_url="https://localhost")
    return OperationsEnvironment(
        engine,
        client,
        environment_id,
        organization_id,
        policy.retention_policy_id,
        metrics,
        inventory,
        authority,
    )


def metric_payload(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "metric_codes": ["net_sales", "orders", "average_order_value", "gross_margin"],
        "scope_label": "广东运营中心",
        "store_ids": [
            str(STORE_A),
            str(STORE_B),
            str(STORE_C),
            str(STORE_D),
        ],
        "from_date": "2026-11-01",
        "to_date": "2026-11-07",
    }
    document.update(changes)
    return document


def issue_payload(query_id: str, **changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "query_id": query_id,
        "name": "天河区域销售波动核查",
        "evidence_ref": "REPORT-1107-0842",
        "hypothesis": "客流下降与活动周期影响，跨日退款与缺货分别核查",
        "owner_id": str(MANAGER),
        "owner_name": "SIMULATED管理",
        "due_date": "2026-12-08",
        "metric_code": "net_sales",
        "metric_version": "v1.6",
        "priority": "高",
        "scope": "广东运营中心 / 2026-11-01 至 2026-11-07",
        "verification_materials": ["销售结算", "退款完成时点", "库存缺货快照"],
    }
    document.update(changes)
    return document
