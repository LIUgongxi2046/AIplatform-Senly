import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.model_gateway.api import install_model_registry
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.simulation import (
    SIMULATED_MODEL_DATA_VERSION,
    SimulatedModelReferences,
    simulated_model_draft,
)
from senly.runtime.cursors import CursorCodec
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
    environment: IdentityEnvironment, gateway_engine: Engine
) -> None:
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    principal = environment.identity.principal.principal_id
    root = Path(__file__).parents[3] / "design/lld"
    schemas = SchemaRegistry(
        json.loads((root / "capabilities.schema.json").read_text()),
        [
            json.loads((root / "shared.schema.json").read_text()),
            json.loads((root / "governance.schema.json").read_text()),
            json.loads((root / "core.schema.json").read_text()),
        ],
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

    def list_authority(
        request: Request,
    ) -> tuple[TrustedExecutionContext | None, list[UUID], str | None]:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        current = identity.read_current(identity.authenticate(request, credentials))
        now = datetime.now(UTC)
        visible = [
            permission.resource_id
            for permission in current.grants
            if permission.action == "model.read"
            and permission.environment_id == environment.settings.environment_id
            and permission.organization_id == organization
            and permission.purpose == "SIMULATED-FR07"
            and permission.valid_from <= now < permission.valid_until
            and permission.revoked_at is None
        ]
        visible.sort(reverse=request.query_params.get("order") == "reverse")
        return (
            (authorize(request, visible[0], "model.read") if visible else None),
            visible,
            "1",
        )

    install_model_registry(
        app,
        ModelRegistry(gateway_engine),
        schemas,
        authorize,
        collection,
        CursorCodec(SecretStr("SIMULATED-model-page-signing-key"), 3600),
        list_authority,
    )
    grant(environment, organization, "model.create")
    token = environment.token()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "SIMULATED-HTTP-model"}
    configured = model_input(uuid4(), uuid4(), principal).definition
    capability = configured.capabilities[0]
    references = SimulatedModelReferences(
        endpoint_ref=configured.endpoint_ref,
        credential_ref=configured.credential_ref,
        auth_policy_ref=configured.auth_policy_ref,
        capability_input_schema_ref=capability.input_schema_ref,
        capability_output_schema_ref=capability.output_schema_ref,
        capability_limits_ref=capability.limits_ref,
        input_limits_ref=configured.input_limits_ref,
        output_limits_ref=configured.output_limits_ref,
        usage_schema_ref=configured.usage_schema_ref,
        usage_mapping_ref=configured.usage_mapping_ref,
        pricing_version=configured.pricing_version,
        data_policy_ref=configured.data_policy_ref,
        retention_policy_id=configured.retention_policy_id,
        service_objective_ref=configured.service_objective_ref,
    )
    body = simulated_model_draft(principal, references).model_dump(mode="json")
    created = client.post("/api/v1/models", json=body, headers=headers)
    assert created.status_code == 201
    model = created.json()
    model_id = UUID(model["model_id"])
    assert created.headers["ETag"] == '"1"'
    assert model["created_by"] == str(principal)
    assert model["owner_id"] == str(principal)
    assert model["status"] == "Draft" and model["verification_state"] == "NOT_RUN"
    assert model["definition"]["model_version"] == SIMULATED_MODEL_DATA_VERSION
    assert model["definition"]["endpoint_ref"] == str(references.endpoint_ref)
    assert model["definition"]["pricing_version"] == str(references.pricing_version)
    grant(environment, model_id, "model.read")
    grant(environment, model_id, "model.update")
    second = client.post(
        "/api/v1/models",
        json={**body, "name": "SIMULATED第二模型"},
        headers={**headers, "Idempotency-Key": "SIMULATED-HTTP-model-2"},
    )
    assert second.status_code == 201
    second_id = UUID(second.json()["model_id"])
    grant(environment, second_id, "model.read")
    hidden = client.post(
        "/api/v1/models",
        json={**body, "name": "SIMULATED受限模型"},
        headers={**headers, "Idempotency-Key": "SIMULATED-HTTP-model-hidden"},
    )
    assert hidden.status_code == 201
    for term, expected in (
        ("第二模型", {str(second_id)}),
        ("MODEL-DIRECTORY", {str(model_id), str(second_id)}),
        (str(model_id).upper(), {str(model_id)}),
        ("受限模型", set[str]()),
        ("%", set[str]()),
    ):
        searched = client.get("/api/v1/models", params={"search": term}, headers=headers)
        assert searched.status_code == 200
        assert {item["model_id"] for item in searched.json()["items"]} == expected
    assert (
        client.get("/api/v1/models", params={"search": "   "}, headers=headers).status_code == 422
    )
    first_page = client.get("/api/v1/models?limit=1", headers=headers)
    assert first_page.status_code == 200
    assert len(first_page.json()["items"]) == 1 and first_page.json()["next_cursor"]
    changed_filter = client.get(
        "/api/v1/models",
        params={"cursor": first_page.json()["next_cursor"], "status": "Draft"},
        headers=headers,
    )
    assert changed_filter.status_code == 403
    changed_search = client.get(
        "/api/v1/models",
        params={"cursor": first_page.json()["next_cursor"], "search": "SIMULATED"},
        headers=headers,
    )
    assert changed_search.status_code == 403
    invalid_cursor = client.get("/api/v1/models", params={"cursor": "invalid"}, headers=headers)
    assert invalid_cursor.status_code == 410
    second_page = client.get(
        "/api/v1/models",
        params={"limit": 1, "cursor": first_page.json()["next_cursor"], "order": "reverse"},
        headers=headers,
    )
    assert second_page.status_code == 200 and second_page.json()["next_cursor"] is None
    assert {
        first_page.json()["items"][0]["model_id"],
        second_page.json()["items"][0]["model_id"],
    } == {
        str(model_id),
        str(second_id),
    }
    filtered = client.get(
        "/api/v1/models", params={"status": "Draft", "owner_id": str(principal)}, headers=headers
    )
    assert filtered.status_code == 200 and len(filtered.json()["items"]) == 2
    current = client.get(f"/api/v1/models/{model_id}", headers=headers)
    assert current.status_code == 200 and current.json() == model
    duplicate = client.post("/api/v1/models", json=body, headers=headers)
    assert duplicate.status_code == 201 and duplicate.json()["model_id"] == str(model_id)
    missing = client.patch(
        f"/api/v1/models/{model_id}", json={"name": "SIMULATED模型名称"}, headers=headers
    )
    assert missing.status_code == 428 and missing.json()["code"] == "MODEL_VERSION_REQUIRED"
    for index, invalid in enumerate(({}, {"name": None}, {"owner_id": None}, {"definition": None})):
        rejected = client.patch(
            f"/api/v1/models/{model_id}",
            json=invalid,
            headers={
                **headers,
                "If-Match": '"1"',
                "Idempotency-Key": f"SIMULATED-HTTP-invalid-{index}",
            },
        )
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "INVALID_MODEL_INPUT"
        assert rejected.json()["retryable"] is False
        current = client.get(f"/api/v1/models/{model_id}", headers=headers)
        assert current.status_code == 200 and current.json() == model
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
    next_definition = {**body["definition"], "model_version": "SIMULATED-http-revision-2"}
    revision = client.patch(
        f"/api/v1/models/{model_id}",
        json={"definition": next_definition},
        headers={**headers, "If-Match": '"2"', "Idempotency-Key": "SIMULATED-HTTP-revision"},
    )
    assert revision.status_code == 200 and revision.json()["revision"] == "2"
    historical = client.get(f"/api/v1/models/{model_id}?revision=1", headers=headers)
    assert historical.status_code == 200
    assert historical.json()["revision"] == "1"
    assert historical.json()["definition"] == body["definition"]
    assert historical.json()["version"] == revision.json()["version"]
    missing_revision = client.get(f"/api/v1/models/{model_id}?revision=3", headers=headers)
    assert missing_revision.status_code == 404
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
    remaining = client.get("/api/v1/models", headers=headers)
    assert remaining.status_code == 200
    assert [item["model_id"] for item in remaining.json()["items"]] == [str(second_id)]
    record = environment.identity
    environment.identity = record.model_copy(
        update={
            "grants": tuple(
                permission for permission in record.grants if permission.resource_id != second_id
            ),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    empty = client.get("/api/v1/models", headers=headers)
    assert empty.status_code == 200 and empty.json()["items"] == []
    unauthenticated = client.get("/api/v1/models")
    assert unauthenticated.status_code == 401
