import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from fastapi.testclient import TestClient
from joserfc.jwk import RSAKey
from pydantic import SecretStr
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.model_gateway.api import install_model_registry
from senly.model_gateway.export_worker import (
    EXPORT_INPUT_SCHEMA,
    EXPORT_NODE_KEY,
    EXPORT_QUEUE,
    EXPORT_RESULT_SCHEMA_REF,
    EXPORT_RESULT_SCHEMA_VERSION,
    ExportAuthority,
    ModelExportWorker,
    simulated_export_manifest,
)
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.simulation import SimulatedModelReferences, simulated_model_draft
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from test_model_api import grant
from test_model_registry import model_input

from tests.security.test_request_identity import IdentityEnvironment, create_environment

PURPOSE = "SIMULATED-FR07"
SCOPE_VERSION = "1"


@pytest.fixture
def directory_environment(signing_key: RSAKey) -> Iterator[IdentityEnvironment]:
    yield from create_environment(signing_key, use_postgres=True)


@pytest.fixture
def environment(directory_environment: IdentityEnvironment) -> IdentityEnvironment:
    return directory_environment


@pytest.fixture
def runtime_engine(engine: Engine) -> Iterator[Engine]:
    runtime = create_engine(engine.url.set(username="senly_c03_runtime"), hide_parameters=True)
    with runtime.connect() as connection:
        assert connection.scalar(text("SELECT current_user")) == "senly_c03_runtime"
    yield runtime
    runtime.dispose()


class Directory:
    def __init__(
        self, environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
    ) -> None:
        self.environment = environment
        self.gateway_engine = gateway_engine
        self.runtime_engine = runtime_engine
        assert isinstance(environment.store, PostgresIdentityStore)
        self.store = environment.store
        self.client: TestClient = environment.client()
        application = cast(FastAPI, self.client.app)
        self.identity = cast(IdentityService, application.state.identity_service)
        self.organization = environment.identity.memberships[0].organization_id
        self.principal = environment.identity.principal.principal_id
        root = Path(__file__).parents[3] / "design/lld"
        documents = [
            json.loads((root / name).read_text())
            for name in [
                "shared.schema.json",
                "core.schema.json",
                "runtime.schema.json",
                "tools.schema.json",
                "metering.schema.json",
            ]
        ]
        self.runtime_schemas = SchemaRegistry(
            documents[0],
            [
                *documents[1:],
                json.loads((root / "capabilities.schema.json").read_text()),
                json.loads((root / "model-export.schema.json").read_text()),
                EXPORT_INPUT_SCHEMA,
            ],
        )
        self.schemas = SchemaRegistry(
            json.loads((root / "capabilities.schema.json").read_text()),
            [
                json.loads((root / "shared.schema.json").read_text()),
                json.loads((root / "governance.schema.json").read_text()),
                json.loads((root / "core.schema.json").read_text()),
                json.loads((root / "runtime.schema.json").read_text()),
                json.loads((root / "tools.schema.json").read_text()),
                json.loads((root / "metering.schema.json").read_text()),
                json.loads((root / "model-export.schema.json").read_text()),
                EXPORT_INPUT_SCHEMA,
            ],
        )
        self.headers = {
            "Authorization": "Bearer " + environment.token(),
            "Idempotency-Key": "SIMULATED-export-created",
        }

        def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
            return self.identity.authorize(
                self.identity.authenticate(request, self.credentials(request)),
                AccessRequest(
                    environment_id=environment.settings.environment_id,
                    organization_id=self.organization,
                    resource_id=resource,
                    action=action,
                    purpose=PURPOSE,
                ),
            )

        def collection(request: Request, action: str) -> TrustedExecutionContext:
            return authorize(request, self.organization, action)

        self.authorize = authorize
        self.collection = collection

        def list_authority(
            request: Request,
        ) -> tuple[TrustedExecutionContext | None, list[UUID], str | None]:
            current = self.identity.read_current(
                self.identity.authenticate(request, self.credentials(request))
            )
            now = datetime.now(UTC)
            visible = [
                permission.resource_id
                for permission in current.grants
                if permission.action == "model.read"
                and permission.environment_id == environment.settings.environment_id
                and permission.organization_id == self.organization
                and permission.purpose == PURPOSE
                and permission.valid_from <= now < permission.valid_until
                and permission.revoked_at is None
            ]
            return (
                (authorize(request, visible[0], "model.read") if visible else None),
                visible,
                SCOPE_VERSION,
            )

        def revalidate(
            request: Request, connection: Connection, model_ids: list[UUID], action: str
        ) -> list[UUID]:
            authenticated = self.identity.authenticate(request, self.credentials(request))
            record = self.identity.validate_current(
                authenticated,
                lambda issuer, subject: self.store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True
                ),
                lambda issuer, token: self.store.is_token_revoked_in_transaction(
                    connection, issuer, token
                ),
                lambda digest: self.store.read_session_in_transaction(
                    connection, digest, restricted_locks=True
                ),
            )
            now = datetime.now(UTC)

            def usable(permission: ResourceGrant) -> bool:
                return (
                    permission.purpose == PURPOSE
                    and permission.environment_id == environment.settings.environment_id
                    and permission.organization_id == self.organization
                    and permission.valid_from <= now < permission.valid_until
                    and permission.revoked_at is None
                )

            if action != "model.read" and not any(
                permission.resource_id == self.organization
                and permission.action == action
                and usable(permission)
                for permission in record.grants
            ):
                raise PermissionError("当前组织没有导出授权")
            readable = {
                permission.resource_id
                for permission in record.grants
                if permission.action == "model.read" and usable(permission)
            }
            return [model_id for model_id in model_ids if model_id in readable]

        self.revalidate = revalidate

        def worker_revalidate(connection: Connection, authority: ExportAuthority) -> list[UUID]:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(authority.environment_id),
                    "organization": str(authority.organization_id),
                },
            )
            locked = connection.execute(
                text("SELECT identity.lock_principal(:environment,:principal)"),
                {
                    "environment": authority.environment_id,
                    "principal": authority.principal_id,
                },
            ).scalar_one()
            if locked is not True:
                raise PermissionError("导出主体已经不可用")
            now = datetime.now(UTC)
            rows = connection.execute(
                text(
                    "SELECT resource_id,action FROM identity.resource_grant "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND purpose=:purpose "
                    "AND revoked_at IS NULL AND valid_from<=:now AND valid_until>:now"
                ),
                {
                    "environment": authority.environment_id,
                    "organization": authority.organization_id,
                    "principal": authority.principal_id,
                    "purpose": authority.purpose,
                    "now": now,
                },
            ).all()
            if authority.scope_version != int(SCOPE_VERSION):
                raise PermissionError("导出范围版本与当前会话不一致")
            if not any(
                row.resource_id == authority.organization_id and row.action == "model.export"
                for row in rows
            ):
                raise PermissionError("当前组织没有导出授权")
            readable = {row.resource_id for row in rows if row.action == "model.read"}
            return [model_id for model_id in authority.model_ids if model_id in readable]

        self.results = ResultStore(
            self.runtime_schemas,
            {
                "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
                "urn:senly:lld:shared:1.0.0#/$defs/MessageContent": "1.0.0",
                "urn:senly:lld:shared:1.0.0#/$defs/MessageResult": "1.0.0",
                "urn:senly:lld:tools:1.0.0#/$defs/ActionResult": "1.0.0",
                EXPORT_RESULT_SCHEMA_REF: EXPORT_RESULT_SCHEMA_VERSION,
            },
        )
        self.application_id = uuid4()
        self.manifest_id = uuid4()
        self.runs = RunService(
            StreamStore(gateway_engine, self.results, timedelta(hours=1)),
            simulated_export_manifest(self.application_id, self.manifest_id, self.results),
            mode="SIMULATED",
        )
        self.registry = ModelRegistry(
            gateway_engine,
            self.runs,
            results=self.results,
            export_application_id=self.application_id,
            export_manifest_id=self.manifest_id,
            export_queue=EXPORT_QUEUE,
            export_node_key=EXPORT_NODE_KEY,
        )
        self.worker = ModelExportWorker(
            runtime_engine,
            RunService(
                StreamStore(runtime_engine, self.results, timedelta(hours=1)),
                simulated_export_manifest(self.application_id, self.manifest_id, self.results),
                mode="SIMULATED",
            ),
            self.results,
            self.registry,
            worker_revalidate,
        )
        install_model_registry(
            application,
            self.registry,
            self.schemas,
            authorize,
            collection,
            CursorCodec(SecretStr("SIMULATED-directory-page-signing-key"), 3600),
            list_authority,
            revalidate,
        )
        grant(environment, self.organization, "model.create")
        grant(environment, self.organization, "model.export")

    def credentials(self, request: Request) -> HTTPAuthorizationCredentials | None:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        return HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None

    def create(self, name: str, key: str) -> UUID:
        configured = model_input(uuid4(), uuid4(), self.principal).definition
        capability = configured.capabilities[0]
        body = simulated_model_draft(
            self.principal,
            SimulatedModelReferences(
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
            ),
        ).model_dump(mode="json")
        created = self.client.post(
            "/api/v1/models",
            json={**body, "name": name},
            headers={**self.headers, "Idempotency-Key": key},
        )
        assert created.status_code == 201, created.text
        model_id = UUID(created.json()["model_id"])
        grant(self.environment, model_id, "model.read")
        grant(self.environment, model_id, "model.update")
        return model_id

    def export_body(self, as_of: str, search: str | None = None) -> dict[str, Any]:
        return {
            "filters": {"search": search, "owner_id": None, "status": None},
            "as_of": as_of,
            "purpose": PURPOSE,
            "expected_scope_version": SCOPE_VERSION,
        }

    def complete(self) -> None:
        outcome = self.worker.run_once(
            self.environment.settings.environment_id, self.organization, self.principal
        )
        assert outcome is True

    def revoke(self, model_id: UUID) -> None:
        record = self.environment.identity
        updated = record.model_copy(
            update={
                "grants": tuple(
                    permission for permission in record.grants if permission.resource_id != model_id
                ),
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
        self.environment.identity = updated
        self.environment.store.put_identity(updated)

    def binding(self, export_id: UUID) -> dict[str, Any]:
        with self.gateway_engine.connect() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(self.environment.settings.environment_id),
                    "organization": str(self.organization),
                },
            )
            row = (
                connection.execute(
                    text(
                        "SELECT b.run_id,b.step_id,b.job_id,r.status AS run_state,"
                        "r.version AS run_version,"
                        "s.status AS step_state,j.status AS job_state "
                        "FROM model_gateway.export_binding b "
                        "JOIN runtime.run r ON r.environment_id=b.environment_id "
                        "AND r.organization_id=b.organization_id AND r.run_id=b.run_id "
                        "JOIN runtime.step s ON s.environment_id=b.environment_id "
                        "AND s.organization_id=b.organization_id AND s.step_id=b.step_id "
                        "AND s.run_id=b.run_id "
                        "JOIN runtime.job j ON j.environment_id=b.environment_id "
                        "AND j.organization_id=b.organization_id AND j.job_id=b.job_id "
                        "AND j.run_id=b.run_id AND j.step_id=b.step_id "
                        "WHERE b.environment_id=:environment AND b.organization_id=:organization "
                        "AND b.export_id=:export"
                    ),
                    {
                        "environment": self.environment.settings.environment_id,
                        "organization": self.organization,
                        "export": export_id,
                    },
                )
                .mappings()
                .one()
            )
            return dict(row)

    def head(self) -> int:
        with self.gateway_engine.connect() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(self.environment.settings.environment_id),
                    "organization": str(self.organization),
                },
            )
            return connection.execute(
                text(
                    "SELECT sequence FROM model_gateway.directory_sequence "
                    "WHERE environment_id=:environment AND organization_id=:organization"
                ),
                {
                    "environment": self.environment.settings.environment_id,
                    "organization": self.organization,
                },
            ).scalar_one()

    def counts(self) -> dict[str, int]:
        with self.gateway_engine.connect() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(self.environment.settings.environment_id),
                    "organization": str(self.organization),
                },
            )

            def count(table: str) -> int:
                return connection.execute(
                    text(
                        f"SELECT count(*) FROM model_gateway.{table} "
                        "WHERE environment_id=:environment AND organization_id=:organization"
                    ),
                    {
                        "environment": self.environment.settings.environment_id,
                        "organization": self.organization,
                    },
                ).scalar_one()

            return {
                "version": count("directory_version"),
                "sequence": count("directory_sequence"),
                "commit": count("directory_commit"),
                "snapshot": count("directory_snapshot"),
                "export": count("export_job"),
            }


def test_fixed_page_keeps_snapshot_versions_after_update(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    created = [
        directory.create("SIMULATED快照甲", "SIMULATED-snapshot-a"),
        directory.create("SIMULATED快照乙", "SIMULATED-snapshot-b"),
        directory.create("SIMULATED快照丙", "SIMULATED-snapshot-c"),
    ]
    first = directory.client.get("/api/v1/models?limit=1", headers=directory.headers)
    assert first.status_code == 200
    page = first.json()
    assert len(page["items"]) == 1 and page["next_cursor"] is not None
    newest = page["items"][0]["model_id"]
    assert newest == str(created[-1])
    as_of = page["as_of"]
    renamed = directory.client.patch(
        f"/api/v1/models/{newest}",
        json={"name": "SIMULATED快照甲更新名称"},
        headers={
            **directory.headers,
            "If-Match": '"1"',
            "Idempotency-Key": "SIMULATED-snapshot-rename",
        },
    )
    assert renamed.status_code == 200
    second = directory.client.get(
        "/api/v1/models?limit=1",
        params={"cursor": page["next_cursor"], "limit": 1},
        headers=directory.headers,
    )
    assert second.status_code == 200
    assert second.json()["as_of"] == as_of
    assert second.json()["items"][0]["model_id"] == str(created[1])
    third = directory.client.get(
        "/api/v1/models?limit=1",
        params={"cursor": second.json()["next_cursor"], "limit": 1},
        headers=directory.headers,
    )
    assert third.status_code == 200, third.text
    assert third.json()["next_cursor"] is None
    assert third.json()["items"][0]["model_id"] == str(created[0])
    live = directory.client.get(f"/api/v1/models/{newest}", headers=directory.headers)
    assert live.status_code == 200 and live.json()["name"] == "SIMULATED快照甲更新名称"
    refreshed = directory.client.get(
        "/api/v1/models", params={"search": "SIMULATED快照甲"}, headers=directory.headers
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["items"][0]["name"] == "SIMULATED快照甲更新名称"
    assert refreshed.json()["as_of"] != as_of


def test_directory_export_fixes_versions_and_reads_back_under_current_authorization(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    created = [
        directory.create("SIMULATED导出甲", "SIMULATED-export-a"),
        directory.create("SIMULATED导出乙", "SIMULATED-export-b"),
    ]
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200
    as_of = page.json()["as_of"]
    unsupported = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body("2020-01-01T00:00:00Z"),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-unsupported"},
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["code"] == "INVALID_MODEL_INPUT"
    body = directory.export_body(as_of)
    created_export = directory.client.post(
        "/api/v1/models/export",
        json=body,
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-first"},
    )
    assert created_export.status_code == 202, created_export.text
    result = created_export.json()
    assert result["state"] == "Pending"
    assert result["checksum"] is None and result["result_ref"] is None
    assert result["scope_snapshot_ref"] and result["run_id"] and result["job_id"]
    export_id = result["export_id"]
    pending_envelope = directory.client.get(
        f"/api/v1/models/export/{export_id}", headers=directory.headers
    )
    assert pending_envelope.status_code == 200, pending_envelope.text
    assert pending_envelope.json()["state"] == "Pending"
    directory.complete()
    envelope = directory.client.get(f"/api/v1/models/export/{export_id}", headers=directory.headers)
    assert envelope.status_code == 200, envelope.text
    ready = envelope.json()
    assert ready["state"] == "Ready"
    assert ready["result_ref"] and len(ready["checksum"]) == 64 and ready["error"] is None
    assert ready["run_id"] == result["run_id"] and ready["job_id"] == result["job_id"]
    checksum = ready["checksum"]
    bound = directory.binding(export_id)
    assert bound["run_id"] == UUID(result["run_id"]) and bound["job_id"] == UUID(result["job_id"])
    assert bound["run_state"] == "Succeeded" and bound["job_state"] == "Completed"
    assert bound["step_state"] == "Succeeded"
    content = directory.client.get(
        f"/api/v1/models/export/{export_id}/content", headers=directory.headers
    )
    assert content.status_code == 200, content.text
    document = content.json()
    output_scope = RunScope(
        environment.settings.environment_id, directory.organization, UUID(result["run_id"])
    )
    output_ref = UUID(ready["result_ref"])
    with runtime_engine.begin() as connection:
        stored = directory.results.row(connection, output_scope, output_ref)
        assert stored["resource_type"] == "step_output"
        assert stored["object_id"] == bound["step_id"]
        assert stored["schema_id"] == EXPORT_RESULT_SCHEMA_REF
    with pytest.raises(ValueError, match="内部结果不能直接发布"):
        with runtime_engine.begin() as connection:
            directory.worker.runs.stream.publish(
                connection, output_scope, "step.updated", result_ref=output_ref
            )
    with pytest.raises(DBAPIError, match="projection_resource_type"):
        with runtime_engine.begin() as connection:
            directory.registry.set_scope(
                connection, output_scope.environment_id, output_scope.organization_id
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.resource_projection(environment_id,organization_id,"
                    "run_id,resource_type,object_id,version,result_ref,sequence) "
                    "VALUES(:environment_id,:organization_id,:run_id,'step_output',"
                    ":step_id,1,:result_ref,1)"
                ),
                {
                    **output_scope.parameters(),
                    "step_id": bound["step_id"],
                    "result_ref": output_ref,
                },
            )
    assert {item["model_id"] for item in document["models"]} == {
        str(model_id) for model_id in created
    }
    assert document["filters"]["status"] is None and document["purpose"] == body["purpose"]
    assert document["history"]["prior_versions"] == []
    assert (
        directory.worker.run_once(
            environment.settings.environment_id, directory.organization, uuid4()
        )
        is False
    )
    replay = directory.client.post(
        "/api/v1/models/export",
        json=body,
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-first"},
    )
    assert replay.status_code == 202 and replay.json()["export_id"] == export_id
    assert replay.json()["state"] == "Ready"
    conflicting = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(as_of, "SIMULATED导出甲"),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-first"},
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["code"] == "IDEMPOTENCY_CONFLICT"
    stale_scope = directory.client.post(
        "/api/v1/models/export",
        json={**body, "expected_scope_version": "2"},
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-scope"},
    )
    assert stale_scope.status_code == 409
    assert stale_scope.json()["code"] == "SCOPE_VERSION_CONFLICT"
    wrong_purpose = directory.client.post(
        "/api/v1/models/export",
        json={**body, "purpose": "SIMULATED-OTHER-PURPOSE"},
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-export-purpose"},
    )
    assert wrong_purpose.status_code == 403
    filtered = directory.client.get(
        "/api/v1/models", params={"search": "SIMULATED导出甲"}, headers=directory.headers
    )
    assert filtered.status_code == 200
    renamed = directory.client.patch(
        f"/api/v1/models/{created[0]}",
        json={"name": "SIMULATED导出甲改名"},
        headers={
            **directory.headers,
            "If-Match": '"1"',
            "Idempotency-Key": "SIMULATED-export-rename",
        },
    )
    assert renamed.status_code == 200
    fixed = directory.client.get(f"/api/v1/models/export/{export_id}", headers=directory.headers)
    assert fixed.status_code == 200
    assert fixed.json()["checksum"] == checksum
    fixed_content = directory.client.get(
        f"/api/v1/models/export/{export_id}/content", headers=directory.headers
    )
    assert fixed_content.status_code == 200
    assert fixed_content.json()["models"] == document["models"]
    directory.revoke(created[1])
    denied = directory.client.get(f"/api/v1/models/export/{export_id}", headers=directory.headers)
    assert denied.status_code == 403
    listed = directory.client.get(
        "/api/v1/models", params={"search": "SIMULATED导出"}, headers=directory.headers
    )
    assert listed.status_code == 200
    assert {item["model_id"] for item in listed.json()["items"]} == {str(created[0])}


def test_directory_reads_do_not_change_persisted_state(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    for index in range(3):
        directory.create(f"SIMULATED只读目录{index}", f"SIMULATED-readonly-{index}")
    before = directory.counts()
    head = directory.head()
    first = directory.client.get("/api/v1/models?limit=1", headers=directory.headers)
    assert first.status_code == 200, first.text
    second = directory.client.get(
        "/api/v1/models?limit=1",
        params={"cursor": first.json()["next_cursor"], "limit": 1},
        headers=directory.headers,
    )
    assert second.status_code == 200, second.text
    third = directory.client.get(
        "/api/v1/models?limit=1",
        params={"cursor": second.json()["next_cursor"], "limit": 1},
        headers=directory.headers,
    )
    assert third.status_code == 200, third.text
    assert directory.counts() == before
    assert directory.head() == head

    exported = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(first.json()["as_of"]),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-readonly-export"},
    )
    assert exported.status_code == 202, exported.text
    after = directory.counts()
    assert after["version"] == before["version"] and after["commit"] == before["commit"]
    assert after["sequence"] == before["sequence"]
    assert after["snapshot"] == before["snapshot"] + 1
    assert after["export"] == before["export"] + 1
    assert directory.head() == head


def test_cancelled_export_preserves_original_run_and_unknown_result(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    directory.create("SIMULATED取消导出", "SIMULATED-cancel-model")
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200
    created = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(page.json()["as_of"]),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-cancel-export"},
    )
    assert created.status_code == 202, created.text
    original = created.json()
    run_id = UUID(original["run_id"])
    grant(environment, run_id, "run.cancel")
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", directory.headers["Authorization"].encode())],
            "client": ("127.0.0.1", 12345),
        }
    )
    context = directory.authorize(request, run_id, "run.cancel")
    bound = directory.binding(UUID(original["export_id"]))
    cancelled, changed = directory.worker.runs.cancel(
        context, run_id, bound["run_version"], "SIMULATED取消目录导出", "SIMULATED-cancel-command"
    )
    assert cancelled.execution_state.value == "Cancelled" and changed is True
    repeated, changed = directory.worker.runs.cancel(
        context, run_id, bound["run_version"], "SIMULATED取消目录导出", "SIMULATED-cancel-command"
    )
    assert repeated.version == cancelled.version and changed is False
    assert directory.worker.run_once(
        environment.settings.environment_id, directory.organization, uuid4()
    )
    before = directory.counts()
    for _ in range(2):
        envelope = directory.client.get(
            f"/api/v1/models/export/{original['export_id']}", headers=directory.headers
        )
        assert envelope.status_code == 200, envelope.text
        result = envelope.json()
        assert result["state"] == "Unknown"
        assert result["run_id"] == original["run_id"]
        assert result["job_id"] == original["job_id"]
        assert result["result_ref"] is None and result["checksum"] is None
    content = directory.client.get(
        f"/api/v1/models/export/{original['export_id']}/content", headers=directory.headers
    )
    assert content.status_code == 404 and content.json()["code"] == "MODEL_UNAVAILABLE"
    assert directory.counts() == before


def test_export_worker_rechecks_revoked_model_before_result_creation(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    with pytest.raises(ValueError, match="同一数据库连接引擎"):
        ModelExportWorker(
            runtime_engine,
            directory.runs,
            directory.results,
            directory.registry,
            directory.worker.revalidate,
        )
    model_id = directory.create("SIMULATED撤权导出", "SIMULATED-revoke-model")
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200
    created = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(page.json()["as_of"]),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-revoke-export"},
    )
    assert created.status_code == 202, created.text
    original = created.json()
    directory.revoke(model_id)
    with pytest.raises(PermissionError, match="当前授权已经变化"):
        directory.complete()
    current = directory.client.get(
        f"/api/v1/models/export/{original['export_id']}", headers=directory.headers
    )
    assert current.status_code == 403, current.text
    with runtime_engine.begin() as connection:
        directory.registry.set_scope(
            connection, environment.settings.environment_id, directory.organization
        )
        row = connection.execute(
            text(
                "SELECT state,result_ref,checksum FROM model_gateway.export_job "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND export_id=:export"
            ),
            {
                "environment": environment.settings.environment_id,
                "organization": directory.organization,
                "export": UUID(original["export_id"]),
            },
        ).one()
        assert row.state == "Pending" and row.result_ref is None and row.checksum is None


def test_export_binding_rejects_foreign_run_records(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    directory.create("SIMULATED绑定甲", "SIMULATED-binding-a")
    directory.create("SIMULATED绑定乙", "SIMULATED-binding-b")
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200
    as_of = page.json()["as_of"]

    def export(key: str) -> str:
        created = directory.client.post(
            "/api/v1/models/export",
            json=directory.export_body(as_of),
            headers={**directory.headers, "Idempotency-Key": key},
        )
        assert created.status_code == 202, created.text
        directory.complete()
        return created.json()["export_id"]

    first = UUID(export("SIMULATED-binding-export-a"))
    second = UUID(export("SIMULATED-binding-export-b"))
    other = directory.binding(second)
    original = directory.binding(first)
    content = directory.client.get(
        f"/api/v1/models/export/{first}/content", headers=directory.headers
    )
    assert content.status_code == 200, content.text
    foreign_content = {**content.json(), "run_id": str(other["run_id"])}
    foreign_scope = RunScope(
        environment.settings.environment_id, directory.organization, other["run_id"]
    )
    with pytest.raises(ValueError, match="同一范围的原Run与Step"):
        with runtime_engine.begin() as connection:
            directory.results.save(
                connection,
                foreign_scope,
                result_ref=uuid4(),
                resource_type="step_output",
                object_id=original["step_id"],
                version=1,
                schema_id=EXPORT_RESULT_SCHEMA_REF,
                schema_version=EXPORT_RESULT_SCHEMA_VERSION,
                content=foreign_content,
            )

    def attempt(export_id: UUID, run_id: UUID, step_id: UUID, job_id: UUID) -> None:
        with gateway_engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(environment.settings.environment_id),
                    "organization": str(directory.organization),
                },
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.export_binding(environment_id,organization_id,"
                    "export_id,run_id,step_id,job_id) VALUES("
                    ":environment,:organization,:export,:run,:step,:job)"
                ),
                {
                    "environment": environment.settings.environment_id,
                    "organization": directory.organization,
                    "export": export_id,
                    "run": run_id,
                    "step": step_id,
                    "job": job_id,
                },
            )

    with pytest.raises(DBAPIError):
        attempt(first, other["run_id"], other["step_id"], other["job_id"])
    own = directory.binding(first)
    with pytest.raises(DBAPIError):
        attempt(first, own["run_id"], own["step_id"], other["job_id"])


def test_recorded_versions_survive_restart_and_reject_mutation(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    model_id = directory.create("SIMULATED版本记录", "SIMULATED-history-a")
    updated = directory.client.patch(
        f"/api/v1/models/{model_id}",
        json={"name": "SIMULATED版本记录二"},
        headers={**directory.headers, "If-Match": '"1"', "Idempotency-Key": "SIMULATED-history-b"},
    )
    assert updated.status_code == 200
    with gateway_engine.connect() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(environment.settings.environment_id),
                "organization": str(directory.organization),
            },
        )
        rows = connection.execute(
            text(
                "SELECT version,source FROM model_gateway.directory_version "
                "WHERE model_id=:model ORDER BY version"
            ),
            {"model": model_id},
        ).all()
        assert [row.version for row in rows] == [1, 2]
        assert {row.source for row in rows} == {"Recorded"}
        missing = connection.execute(
            text(
                "SELECT count(*) FROM model_gateway.model_resource resource WHERE NOT EXISTS ("
                "SELECT 1 FROM model_gateway.directory_version version "
                "WHERE version.environment_id=resource.environment_id "
                "AND version.organization_id=resource.organization_id "
                "AND version.model_id=resource.model_id "
                "AND version.version=resource.version)"
            )
        ).scalar_one()
        assert missing == 0
    with pytest.raises(DBAPIError, match="Immutable metering evidence"):
        with gateway_engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(environment.settings.environment_id),
                    "organization": str(directory.organization),
                },
            )
            connection.execute(
                text(
                    "UPDATE model_gateway.directory_version SET source='Backfilled' "
                    "WHERE model_id=:model"
                ),
                {"model": model_id},
            )
