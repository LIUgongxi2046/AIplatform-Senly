import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import SimulatedRetentionPolicySource
from senly.ontology.api import install_ontology
from sqlalchemy import create_engine
from starlette.testclient import TestClient

from tests.acceptance.group9_support import DEVELOPER, OntologyEnvironment, schemas


@pytest.fixture
def ontology():
    engine = create_engine(os.environ["SENLY_FR41_DATABASE_URL"], hide_parameters=True)
    environment_id, organization_id = uuid4(), uuid4()
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = uuid4()
        return await call_next(request)

    def authorize(request, resource, action, credentials):
        now = datetime.now(UTC)
        identity = AuthenticatedIdentity(
            principal_id=DEVELOPER, issuer="urn:senly:simulated", subject=str(DEVELOPER),
            client_id="simulated-web", transport="SESSION", issued_at=now,
            expires_at=now + timedelta(hours=1), token_id=None, session_digest=None,
        )
        context = TrustedExecutionContext(
            environment_id=environment_id, organization_id=organization_id,
            resource_id=resource, action=action, purpose="SIMULATED-FR41",
            initiator_id=DEVELOPER, executor_id=DEVELOPER, department_id=None,
            responsible_employee_id=None, cost_center_id=None, budget_scope_id=None,
            delegation_id=None, delegation_approval_ref=None, grant_id=uuid4(),
            approval_ref=uuid4(), policy_version="1", initiator_policy_version="1",
            checked_at=now,
        )
        return identity, context

    install_ontology(
        app, engine=engine, audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource(()), authorize=authorize,
    )
    with TestClient(app, base_url="https://localhost") as client:
        yield OntologyEnvironment(engine, client, environment_id, organization_id)
    engine.dispose()
