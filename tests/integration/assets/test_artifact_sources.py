import hashlib
from uuid import UUID, uuid4

import pytest
import rfc8785
from fastapi import Request
from senly.assets.errors import AssetFailure
from senly.assets.sources import ArtifactSourceResolver
from senly.contracts.core_models import ControlledResult
from senly.contracts.model_export_models import ModelDirectoryExportResult
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import RunScope
from sqlalchemy.engine import Connection, Engine
from test_model_api import grant
from test_model_directory_export import Directory

from tests.security.test_request_identity import IdentityEnvironment


def test_current_signed_actor_resolves_original_model_output_and_rechecks_revocation(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    model_id = directory.create("SIMULATED成果来源", "SIMULATED-artifact-source-model")
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200
    created = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(page.json()["as_of"]),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-artifact-source-export"},
    )
    assert created.status_code == 202
    export_id = UUID(created.json()["export_id"])
    directory.complete()
    ready = directory.client.get(f"/api/v1/models/export/{export_id}", headers=directory.headers)
    assert ready.status_code == 200 and ready.json()["state"] == "Ready"
    output = directory.client.get(
        f"/api/v1/models/export/{export_id}/content", headers=directory.headers
    )
    assert output.status_code == 200
    binding = directory.binding(export_id)
    source_run_id = binding["run_id"]
    result_ref = UUID(ready.json()["result_ref"])
    for resource, action in (
        (directory.organization, "artifact.create"),
        (source_run_id, "run.read"),
        (binding["step_id"], "result.read"),
    ):
        grant(environment, resource, action)

    def current_request() -> Request:
        return Request(
            {
                "type": "http",
                "headers": [(b"authorization", ("Bearer " + environment.token()).encode())],
            }
        )

    context = directory.authorize(current_request(), directory.organization, "artifact.create")

    def authorize(connection: Connection, resource: UUID, action: str) -> None:
        request = current_request()
        trusted = directory.identity.authenticate(request, directory.credentials(request))
        current = directory.authorize(request, resource, action)
        assert current.executor_id == context.executor_id
        require_current_authorization(
            connection,
            directory.store,
            directory.identity,
            current,
            resource,
            action,
            restricted_locks=True,
            authenticated_identity=trusted,
        )

    def result_authority(
        connection: Connection,
        original: TrustedExecutionContext,
        scope: RunScope,
        object_id: UUID,
        resource_type: str,
    ) -> None:
        assert original == context
        assert scope.environment_id == context.environment_id
        assert scope.organization_id == context.organization_id
        authorize(connection, object_id, "run.read" if resource_type == "run" else "result.read")

    def source_authority(
        connection: Connection,
        original: TrustedExecutionContext,
        scope: RunScope,
        result: ControlledResult,
    ) -> None:
        assert original == context
        assert str(result.schema_id) == (
            "urn:senly:lld:model-export:1.0.0#/$defs/ModelDirectoryExportResult"
        )
        document = ModelDirectoryExportResult.model_validate(result.content)
        assert document.run_id == scope.run_id
        authorize(connection, directory.organization, "model.export")
        for model in document.models:
            authorize(connection, model.model_id, "model.read")

    resolver = ArtifactSourceResolver(directory.results, result_authority, source_authority)
    with runtime_engine.begin() as connection:
        resolved = resolver.resolve(connection, context, source_run_id, [result_ref])
        assert len(resolved) == 1 and resolved[0].result_ref == result_ref
        assert (
            resolved[0].content_checksum == hashlib.sha256(rfc8785.dumps(output.json())).hexdigest()
        )
        resolver.verify(connection, context, source_run_id, [result_ref], resolved)
    with pytest.raises(AssetFailure), runtime_engine.begin() as connection:
        resolver.resolve(connection, context, source_run_id, [result_ref, result_ref])
    unavailable_run = uuid4()
    grant(environment, unavailable_run, "run.read")
    with pytest.raises(AssetFailure), runtime_engine.begin() as connection:
        resolver.resolve(connection, context, unavailable_run, [])
    changed = resolved[0].model_copy(update={"content_checksum": "0" * 64})
    with pytest.raises(AssetFailure), runtime_engine.begin() as connection:
        resolver.verify(connection, context, source_run_id, [result_ref], [changed])
    directory.revoke(model_id)
    with pytest.raises(IdentityFailure), runtime_engine.begin() as connection:
        resolver.verify(connection, context, source_run_id, [result_ref], resolved)
    directory.client.close()
