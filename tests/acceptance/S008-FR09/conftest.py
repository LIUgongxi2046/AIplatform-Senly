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
from senly.tooling.api import install_tooling
from senly.tooling.service import ToolingFailure, seed_reference_data
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")
TOOL_METRICS = "TOOL-METRICS"
TOOL_REPLENISH = "TOOL-REPLENISH"
API_METRICS = "API-TOOL-METRICS"
MCP_SERVICE = UUID(int=7)

_schemas: SchemaRegistry | None = None


def schemas() -> SchemaRegistry:
    global _schemas
    if _schemas is None:
        documents = {
            path.name: json.loads(path.read_text())
            for path in (ROOT / "design/lld").glob("*.schema.json")
            if path.name != "sample.schema.json"
        }
        _schemas = SchemaRegistry(
            documents["governance.schema.json"],
            [document for name, document in documents.items() if name != "governance.schema.json"],
        )
    return _schemas


@dataclass
class ToolingEnvironment:
    engine: Engine
    client: TestClient
    environment_id: UUID
    organization_id: UUID

    def headers(
        self,
        grants: set[str],
        *,
        actor: UUID = EMPLOYEE,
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
            result["If-Match"] = '"' + version + '"'
        return result

    def count_audit(self, event_type: str) -> int:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(self.environment_id),
                    "organization": str(self.organization_id),
                },
            )
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM governance.audit_event "
                        "WHERE environment_id=:environment AND event_type=:event"
                    ),
                    {
                        "environment": str(self.environment_id),
                        "event": event_type,
                    },
                ).scalar_one()
            )

    def count_calls(self) -> int:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(self.environment_id),
                    "organization": str(self.organization_id),
                },
            )
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM tooling.call_record WHERE environment_id=:environment"
                    ),
                    {"environment": str(self.environment_id)},
                ).scalar_one()
            )


def build_environment() -> ToolingEnvironment:
    url = os.environ["SENLY_FR09_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR09-policy",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    app.state.request_id = uuid4()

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
            raise ToolingFailure(403, "TOOLING_SCOPE_DENIED", "当前主体没有该动作授权")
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
            organization_id=organization_id,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-FR09",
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

    install_tooling(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        display_name=lambda identity: {
            EMPLOYEE: "SIMULATED员工",
            MANAGER: "SIMULATED管理",
            OTHER: "SIMULATED其他",
        }.get(identity.principal_id, str(identity.principal_id)),
        mode="SIMULATED",
        ensure_tables=False,
    )
    seed_reference_data(
        engine,
        environment_id,
        organization_id,
        actor_id=EMPLOYEE,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
    )
    client = TestClient(app, base_url="https://localhost")
    return ToolingEnvironment(engine, client, environment_id, organization_id)


@pytest.fixture(scope="module")
def tooling() -> Iterator[ToolingEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
