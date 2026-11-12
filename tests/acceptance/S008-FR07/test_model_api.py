import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.model_gateway.api import install_model_registry
from senly.model_gateway.registry import ModelRegistry
from sqlalchemy.engine import Engine
from test_model_registry import model_input

from tests.security.test_request_identity import IdentityEnvironment


def grant(environment: IdentityEnvironment, resource: UUID, action: str) -> None:
    record = environment.identity
    now = datetime.now(UTC)
    permission = ResourceGrant(
        environment_id=record.environment_id,
        organization_id=record.memberships[0].organization_id,
        resource_id=resource,
        action=action,
        purpose="SIMULATED-FR07",
        grant_id=uuid4(),
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        approval_ref=uuid4(),
    )
    updated = record.model_copy(
        update={
            "grants": (*record.grants, permission),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = updated
    environment.store.put_identity(updated)


def test_current_signed_identity_registers_reads_and_updates_model_through_http(
    environment: IdentityEnvironment, engine: Engine
) -> None:
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    principal = environment.identity.principal.principal_id
    root = Path(__file__).parents[3] / "design/lld"
    schemas = SchemaRegistry(
        json.loads((root / "capabilities.schema.json").read_text()),
        [json.loads((root / "shared.schema.json").read_text())],
    )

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

    def collection(request: Request, action: str) -> TrustedExecutionContext:
        return authorize(request, organization, action)

    install_model_registry(app, ModelRegistry(engine), schemas, authorize, collection)
    grant(environment, organization, "model.create")
    token = environment.token()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "SIMULATED-HTTP-model"}
    body = model_input(uuid4(), uuid4(), principal).model_dump(mode="json")
    created = client.post("/api/v1/models", json=body, headers=headers)
    assert created.status_code == 201
    model = created.json()
    model_id = UUID(model["model_id"])
    assert created.headers["ETag"] == '"1"'
    assert model["created_by"] == str(principal)
    grant(environment, model_id, "model.read")
    grant(environment, model_id, "model.update")
    current = client.get(f"/api/v1/models/{model_id}", headers=headers)
    assert current.status_code == 200 and current.json() == model
    duplicate = client.post("/api/v1/models", json=body, headers=headers)
    assert duplicate.status_code == 201 and duplicate.json()["model_id"] == str(model_id)
    missing = client.patch(
        f"/api/v1/models/{model_id}", json={"name": "SIMULATED模型名称"}, headers=headers
    )
    assert missing.status_code == 428 and missing.json()["code"] == "MODEL_VERSION_REQUIRED"
    updated = client.patch(
        f"/api/v1/models/{model_id}",
        json={"name": "SIMULATED模型名称"},
        headers={**headers, "If-Match": '"1"', "Idempotency-Key": "SIMULATED-HTTP-update"},
    )
    assert updated.status_code == 200 and updated.headers["ETag"] == '"2"'
    assert updated.json()["name"] == "SIMULATED模型名称"
    conflict = client.patch(
        f"/api/v1/models/{model_id}",
        json={"name": "SIMULATED过期版本请求"},
        headers={**headers, "If-Match": '"1"', "Idempotency-Key": "SIMULATED-HTTP-stale"},
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "MODEL_VERSION_CONFLICT"
    current = client.get(f"/api/v1/models/{model_id}", headers=headers)
    assert current.status_code == 200 and current.json() == updated.json()
    record = environment.identity
    revoked = record.model_copy(
        update={
            "grants": tuple(
                permission for permission in record.grants if permission.resource_id != model_id
            ),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = revoked
    environment.store.put_identity(revoked)
    denied = client.get(f"/api/v1/models/{model_id}", headers=headers)
    assert denied.status_code == 403
