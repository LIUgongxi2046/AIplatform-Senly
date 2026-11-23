import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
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
from senly.runtime.results import RunScope
from sqlalchemy.engine import Connection, Engine
from test_model_api import grant
from test_model_registry import administrator, model_input

from tests.security.test_request_identity import IdentityEnvironment


def test_fr07_management_http_writes_disable_rotation_access_and_budget(
    environment: IdentityEnvironment, gateway_engine: Engine
) -> None:
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    store = cast(PostgresIdentityStore, environment.store)
    organization = environment.identity.memberships[0].organization_id
    principal = environment.identity.principal.principal_id
    root = Path(__file__).parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    catalog = documents[0]
    schemas = SchemaRegistry(catalog, [item for item in documents if item is not catalog])
    audit = AuditStore(schemas)
    registry = ModelRegistry(gateway_engine, audit=audit)
    scope = RunScope(environment.settings.environment_id, organization, uuid4())
    model = registry.create(
        administrator(scope, principal, organization, "model.create"),
        model_input(uuid4(), uuid4(), principal),
        "SIMULATED-management-model",
    )

    def authenticate(request: Request):  # type: ignore[no-untyped-def]
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        return identity.authenticate(request, credentials)

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        return identity.authorize(
            authenticate(request),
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

    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    authenticated_by_principal = {authenticated.principal_id: authenticated}

    def budget_authorize(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> None:
        require_current_authorization(
            connection,
            store,
            identity,
            context,
            resource,
            action,
            restricted_locks=True,
            authenticated_identity=authenticated_by_principal[context.executor_id],
        )

    install_model_management(
        app,
        registry,
        BudgetApprovalService(gateway_engine, budget_authorize),
        MeteringQueries(gateway_engine),
        ModelAccessService(gateway_engine, audit),
        CredentialRotationService(gateway_engine, audit),
        authorize,
        collection,
    )
    token = environment.token()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "SIMULATED-management"}
    for action in ("model.read", "model.update", "model.disable"):
        grant(environment, model.model_id, action)
    grant(environment, organization, "budget_scope.read")
    grant(environment, organization, "budget_scope.create")
    grant(environment, organization, "usage.read")
    grant(environment, model.model_id, "model.access.request")
    grant(environment, organization, "model.access.read")
    scope_ref, policy_ref, impact_ref = uuid4(), uuid4(), uuid4()
    disabled = client.post(
        f"/api/v1/models/{model.model_id}/disable",
        headers={
            **headers,
            "If-Match": f'"{model.version}"',
            "Idempotency-Key": "SIMULATED-management-disable",
        },
        json={
            "revision": model.revision,
            "mode": "EMERGENCY",
            "scope_ref": str(scope_ref),
            "policy_ref": str(policy_ref),
            "impact_snapshot_ref": str(impact_ref),
            "effective_at": None,
            "existing_run_set_ref": None,
            "continuation_policy_ref": None,
            "owner_id": str(principal),
            "reason": "SIMULATED紧急停用",
        },
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "Disabled"
    history = client.get(f"/api/v1/models/{model.model_id}/history", headers=headers)
    assert history.status_code == 200
    assert any(item["event_type"] == "model_state_changed" for item in history.json())
    rotation = client.post(
        f"/api/v1/models/{model.model_id}/credential-rotations",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-rotate"},
        json={
            "model_id": str(model.model_id),
            "environment": "PRODUCTION",
            "credential_ref": str(model.definition.credential_ref),
            "rotation_version": "secret-v202611",
            "service_owner": "SIMULATED服务负责人",
            "verification_task": "SIMULATED-CHECK",
            "recovery_condition": "当前版本鉴权、组织范围与路由回归通过",
            "reason": "SIMULATED轮换",
            "expected_model_version": model.version,
        },
    )
    assert rotation.status_code == 201, rotation.text
    rotation_id = rotation.json()["rotation_id"]
    assert rotation.json()["status"] == "RotationPending"
    verified = client.post(
        f"/api/v1/models/{model.model_id}/credential-rotations/{rotation_id}/verify",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-verify"},
        json={
            "expected_version": rotation.json()["version"],
            "result": "Passed",
            "verification_ref": str(uuid4()),
        },
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "Verified"
    recovered = client.post(
        f"/api/v1/models/{model.model_id}/credential-rotations/{rotation_id}/recover",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-recover"},
        json={"expected_version": verified.json()["version"]},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "Recovered"
    rotations = client.get(f"/api/v1/models/{model.model_id}/credential-rotations", headers=headers)
    assert rotations.status_code == 200
    assert rotations.json()["items"][0]["status"] == "Recovered"
    history = client.get(f"/api/v1/models/{model.model_id}/history", headers=headers)
    assert any(item["event_type"] == "model_credential_recovered" for item in history.json())
    access = client.post(
        "/api/v1/model-access",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-access"},
        json={
            "model_id": str(model.model_id),
            "model_revision": 1,
            "consumer_kind": "APPLICATION",
            "consumer_id": str(uuid4()),
            "application_id": str(uuid4()),
            "environment": "PRODUCTION",
            "purpose": "SIMULATED-FR07",
            "actions": ["model.call"],
            "scope_ref": str(scope_ref),
            "budget_scope_id": str(uuid4()),
            "quota_policy_ref": str(uuid4()),
            "valid_from": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "reason": "SIMULATED模型调用授权",
        },
    )
    assert access.status_code == 201, access.text
    access_id = access.json()["access_id"]
    grant(environment, UUID(access_id), "model.access.revoke")
    listed = client.get("/api/v1/model-access", headers=headers)
    assert listed.status_code == 200
    assert [item["access_id"] for item in listed.json()["items"]] == [access_id]
    revoked = client.post(
        f"/api/v1/model-access/{access_id}/revoke",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-revoke"},
        json={"expected_version": access.json()["version"], "reason": "SIMULATED收回"},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "Revoked"
    created_scope = client.post(
        "/api/v1/budget-scopes",
        headers={**headers, "Idempotency-Key": "SIMULATED-management-budget"},
        json={
            "parent_scope_id": None,
            "scope_kind": "COST_CENTER",
            "subject_ref": str(uuid4()),
            "currency": "CNY",
            "requested_limit_amount": "2000",
            "valid_from": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "valid_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
            "reason": "SIMULATED预算申请",
            "evidence_refs": [str(uuid4())],
        },
    )
    assert created_scope.status_code == 201, created_scope.text
    assert created_scope.json()["state"] == "Draft"
    grant(environment, UUID(created_scope.json()["scope_id"]), "budget_scope.read")
    scopes = client.get("/api/v1/budget-scopes", headers=headers)
    assert scopes.status_code == 200
    assert created_scope.json()["scope_id"] in {item["scope_id"] for item in scopes.json()["items"]}
    summary = client.get(
        "/api/v1/usage/summary",
        headers=headers,
        params={
            "since": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
    )
    assert summary.status_code == 200
    assert summary.json()["items"] == []
