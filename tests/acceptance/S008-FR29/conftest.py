import os
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).parents[3]))

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.ontology.api import install_ontology
from senly.ontology.service import OntologyFailure
from sqlalchemy import create_engine
from starlette.testclient import TestClient

from tests.acceptance.group9_support import OntologyEnvironment, schemas


def build_environment() -> OntologyEnvironment:
    url = os.environ["SENLY_FR29_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR29-policy",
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
        grants = set(request.headers.get("X-Test-Grants", "").split(","))
        if action not in grants:
            raise OntologyFailure(403, "ONTOLOGY_SCOPE_DENIED", "当前主体没有该动作授权")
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
            purpose="SIMULATED-FR29",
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

    install_ontology(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        display_name=lambda identity: "SIMULATED开发",
        ensure_tables=os.environ.get("SENLY_FR29_SCHEMA_MIGRATED") != "1",
    )
    client = TestClient(app, base_url="https://localhost")
    return OntologyEnvironment(engine, client, environment_id, organization_id)


@pytest.fixture(scope="module")
def ontology() -> Iterator[OntologyEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
