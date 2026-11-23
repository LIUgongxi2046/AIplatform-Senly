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
from senly.context.api import install_context
from senly.context.service import ContextFailure, seed_reference_data
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
MANAGER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")
DEVICE_SESSION = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")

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
            [
                document
                for name, document in documents.items()
                if name != "governance.schema.json"
            ],
        )
    return _schemas


@dataclass
class ContextEnvironment:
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
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result

    def count_audit(self, event_type: str) -> int:
        with self.engine.connect() as connection:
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
                        "environment": self.environment_id,
                        "event": event_type,
                    },
                ).scalar_one()
            )

    def target_id(self) -> str:
        listing = self.client.get(
            "/api/v1/context/targets",
            headers=self.headers(READ),
        )
        assert listing.status_code == 200, listing.text
        return listing.json()["items"][0]["target_id"]


READ = {
    "context_grant.read",
    "context_grant.write",
    "context_grant.revoke",
    "context.policy.read",
    "context.policy.write",
    "context.target.read",
    "context.terms.read",
    "context.voice.read",
    "context.draft.write",
}


def build_environment() -> ContextEnvironment:
    url = os.environ["SENLY_FR35_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR35-policy",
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
            raise ContextFailure(403, "CONTEXT_SCOPE_DENIED", "当前主体没有该动作授权")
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
            purpose="SIMULATED-FR35",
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

    install_context(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        ensure_tables=os.environ.get("SENLY_FR35_SCHEMA_MIGRATED") != "1",
    )
    seed_reference_data(
        engine,
        environment_id,
        organization_id,
        actor_id=EMPLOYEE,
    )
    client = TestClient(app, base_url="https://localhost")
    return ContextEnvironment(engine, client, environment_id, organization_id)


@pytest.fixture(scope="module")
def context() -> Iterator[ContextEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
