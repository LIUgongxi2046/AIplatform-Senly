import json
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.approval import BudgetApprovalService
from senly.metering.queries import MeteringQueries
from senly.model_gateway.access import ModelAccessService
from senly.model_gateway.credential import CredentialRotationService
from senly.model_gateway.management import install_model_management
from senly.model_gateway.registry import ModelRegistry
from sqlalchemy.engine import Engine
from test_model_api import grant
from test_model_registry import model_input

from tests.security.test_request_identity import IdentityEnvironment


def test_client_cannot_create_verification_result(
    environment: IdentityEnvironment, gateway_engine: Engine
) -> None:
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    principal = environment.identity.principal.principal_id

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        return identity.authorize(
            identity.authenticate(request, credentials),
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR07",
            ),
        )

    grant(environment, organization, "model.create")
    token = environment.token()
    request = Request(
        {"type": "http", "headers": [(b"authorization", ("Bearer " + token).encode())]}
    )
    registry = ModelRegistry(gateway_engine)
    model = registry.create(
        authorize(request, organization, "model.create"),
        model_input(uuid4(), uuid4(), principal),
        "SIMULATED-client-verification-denial",
    )
    grant(environment, model.model_id, "model.verify")
    assert isinstance(environment.store, PostgresIdentityStore)
    store = environment.store
    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    schema_root = Path(__file__).parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in schema_root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    audit = AuditStore(SchemaRegistry(documents[0], documents[1:]))

    def collection(request: Request, action: str) -> TrustedExecutionContext:
        return authorize(request, organization, action)

    install_model_management(
        app,
        registry,
        BudgetApprovalService(
            gateway_engine,
            lambda connection, context, resource, action: require_current_authorization(
                connection,
                store,
                identity,
                context,
                resource,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            ),
        ),
        MeteringQueries(gateway_engine),
        ModelAccessService(gateway_engine, audit),
        CredentialRotationService(gateway_engine, audit),
        authorize,
        collection,
    )
    payload: dict[str, JsonValue] = {
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(organization),
        "verification_id": str(uuid4()),
        "resource_kind": "MODEL",
        "resource_id": str(model.model_id),
        "revision": model.revision,
        "profile_ref": str(uuid4()),
        "run_id": str(uuid4()),
        "call_ids": [],
        "status": "Pending",
        "checks": [],
        "result_ref": None,
        "error": None,
    }
    response = client.post(
        f"/api/v1/models/{model.model_id}/verifications",
        json=payload,
        headers={"Authorization": "Bearer " + environment.token()},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_MODEL_INPUT"
    with gateway_engine.begin() as connection:
        current = registry.current(
            connection, environment.settings.environment_id, organization, model.model_id
        )
    assert current.verification_state.value == "NOT_RUN"
