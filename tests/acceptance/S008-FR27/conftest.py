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
from senly.opportunities.api import install_opportunities
from senly.opportunities.service import OpportunityFailure
from senly.readiness.api import install_readiness
from senly.readiness.service import ReadinessFailure, ReadinessService
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
OWNER = UUID("11111111-1111-4111-8111-111111111111")
RECEIVER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")
ORG_A = UUID("aaaa0000-0000-4000-8000-000000000001")
ORG_B = UUID("bbbb0000-0000-4000-8000-000000000002")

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
class ReadinessEnvironment:
    engine: Engine
    opportunities_engine: Engine
    client: TestClient
    service: ReadinessService
    environment_id: UUID
    organization_id: UUID
    other_organization_id: UUID

    def headers(
        self,
        grants: set[str],
        *,
        actor: UUID = OWNER,
        org_id: UUID | None = None,
        key: str | None = None,
        version: str | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
            "X-Test-Org": str(org_id or self.organization_id),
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
                        "WHERE environment_id=:environment AND organization_id=:org "
                        "AND event_type=:event"
                    ),
                    {
                        "environment": str(self.environment_id),
                        "org": str(self.organization_id),
                        "event": event_type,
                    },
                ).scalar_one()
            )


def build_environment() -> ReadinessEnvironment:
    readiness_url = os.environ["SENLY_READINESS_DATABASE_URL"]
    opp_url = os.environ["SENLY_OPPORTUNITIES_DATABASE_URL"]
    engine = create_engine(readiness_url, hide_parameters=True)
    opp_engine = create_engine(opp_url, hide_parameters=True)
    environment_id = uuid4()
    org_a = ORG_A
    org_b = ORG_B
    now = datetime.now(UTC)
    policies = SimulatedRetentionPolicySource(
        (
            RetentionPolicy(
                environment_id=environment_id,
                organization_id=org_a,
                retention_policy_id=uuid4(),
                source_ref="SIMULATED-FR27-policy-a",
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
            ),
            RetentionPolicy(
                environment_id=environment_id,
                organization_id=org_b,
                retention_policy_id=uuid4(),
                source_ref="SIMULATED-FR27-policy-b",
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
            ),
        )
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    names = {
        OWNER: "SIMULATED用例负责人",
        RECEIVER: "SIMULATED业务接收人",
        OTHER: "SIMULATED评审人",
    }

    def authorize_factory(error_cls: type[Exception], code: str):
        def authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            del credentials
            actor = UUID(request.headers["X-Test-Actor"])
            org_id = UUID(request.headers.get("X-Test-Org", str(org_a)))
            grants = set(request.headers.get("X-Test-Grants", "").split(","))
            if action not in grants:
                raise error_cls(403, code, "当前主体没有该动作授权")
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
                organization_id=org_id,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR27",
                initiator_id=actor,
                executor_id=actor,
                department_id=None,
                responsible_employee_id=actor,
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

        return authorize

    audit = AuditStore(schemas())
    readiness_service = install_readiness(
        app,
        engine=engine,
        audit=audit,
        policies=policies,
        authorize=authorize_factory(ReadinessFailure, "READINESS_SCOPE_DENIED"),
        principal_name=names.get,
    )
    install_opportunities(
        app,
        engine=opp_engine,
        audit=audit,
        policies=policies,
        authorize=authorize_factory(OpportunityFailure, "OPPORTUNITY_SCOPE_DENIED"),
        display_name=lambda identity: names.get(identity.principal_id, str(identity.principal_id)),
        principal_name=names.get,
        readiness_reader=readiness_service.read_snapshot,
    )
    client = TestClient(app, base_url="https://localhost")
    return ReadinessEnvironment(
        engine=engine,
        opportunities_engine=opp_engine,
        client=client,
        service=readiness_service,
        environment_id=environment_id,
        organization_id=org_a,
        other_organization_id=org_b,
    )


@pytest.fixture
def readiness_env() -> Iterator[ReadinessEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
    environment.opportunities_engine.dispose()
