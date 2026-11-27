import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.replenishment.api import install_replenishment
from senly.replenishment.service import ReplenishmentFailure, seed_reference_data
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
PLANNER = UUID("11111111-1111-4111-8111-111111111111")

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


@dataclass
class ReplenishmentEnvironment:
    engine: Engine
    client: TestClient
    environment_id: UUID
    organization_id: UUID

    def headers(
        self,
        grants: set[str],
        *,
        actor: UUID = PLANNER,
        key: str | None = None,
        org_id: UUID | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if org_id is not None:
            result["X-Test-Org"] = str(org_id)
        if key is not None:
            result["Idempotency-Key"] = key
        return result


def build_environment() -> ReplenishmentEnvironment:
    url = os.environ.get("SENLY_FR23_DATABASE_URL") or os.environ["SENLY_TEST_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR23-policy",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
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
        org = UUID(request.headers.get("X-Test-Org", str(organization_id)))
        grants = set(request.headers.get("X-Test-Grants", "").split(","))
        if action not in grants:
            raise ReplenishmentFailure(
                403, "REPLENISHMENT_SCOPE_DENIED", "当前主体没有该动作授权"
            )
        checked_at = datetime.now(UTC)
        identity = AuthenticatedIdentity(
            principal_id=actor,
            issuer="urn:senly:simulated",
            subject=str(actor),
            client_id="simulated-web",
            transport="SESSION",
            issued_at=checked_at,
            expires_at=checked_at + timedelta(hours=1),
            token_id=None,
            session_digest=None,
        )
        context = TrustedExecutionContext(
            environment_id=environment_id,
            organization_id=org,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-FR23",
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
            checked_at=checked_at,
        )
        return identity, context

    install_replenishment(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        on_plan_adopted=lambda _ctx, plan, _note: (
            f"APR-{plan.plan_code}",
            f"FUL-{plan.plan_code}",
        ),
        ensure_tables=True,
    )
    seed_reference_data(engine, environment_id, organization_id, actor_id=PLANNER)
    client = TestClient(app, base_url="https://localhost")
    return ReplenishmentEnvironment(engine, client, environment_id, organization_id)


@pytest.fixture
def replenishment() -> Iterator[ReplenishmentEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
