import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from pydantic import SecretStr
from senly.contracts.core_models import SessionScope
from senly.contracts.models import CreateRunRequest, RunInput3
from senly.identity.models import AccessRequest, SessionRecord, TrustedExecutionContext
from senly.model_gateway.export_authority import (
    ModelExportAuthorityStore,
    revalidate_export_authority,
)
from senly.model_gateway.export_worker import ExportAuthority, SimulatedExportManifestProvider
from senly.model_gateway.runtime_authority import ModelExportRunAuthority
from senly.runtime.admission import SimulatedManifestProvider
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import event, text
from sqlalchemy.engine import Connection, Engine
from test_model_api import grant
from test_model_directory_export import Directory
from test_model_directory_export import runtime_engine as runtime_engine
from test_model_registry import model_input

from tests.integration.identity.test_management_directory import seed_organization
from tests.security.test_request_identity import IdentityEnvironment, start_browser_login


def test_export_with_current_cookie_session(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    directory.create("SIMULATED会话模型", "SIMULATED-session-model")
    callback = start_browser_login(environment, directory.client)
    assert (
        directory.client.get(
            "/api/v1/auth/callback", params=callback, follow_redirects=False
        ).status_code
        == 303
    )
    csrf = directory.client.cookies["senly_csrf"]
    headers = {"Origin": "https://localhost", "X-CSRF-Token": csrf}
    membership = environment.identity.memberships[0]
    selection = {
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(directory.organization),
        "membership_id": str(membership.membership_id),
        "position_id": str(membership.position_id),
        "purpose": "SIMULATED-FR07",
        "policy_version": environment.identity.policy_version,
        "expected_scope_version": None,
    }
    assert directory.client.post("/api/v1/session/scope", json=selection).status_code == 403
    assert (
        directory.client.post(
            "/api/v1/session/scope",
            json=selection,
            headers={
                **headers,
                "Origin": "https://invalid.example",
                "Idempotency-Key": "bad-origin",
            },
        ).status_code
        == 403
    )
    response = directory.client.post(
        "/api/v1/session/scope",
        json=selection,
        headers={**headers, "Idempotency-Key": "SIMULATED-session-scope"},
    )
    assert response.status_code == 200, response.text
    selected = response.json()["current_scope"]

    def current_scope(request: Request) -> SessionScope | None:
        authenticated = directory.identity.authenticate(request, directory.credentials(request))
        if authenticated.transport == "BEARER":
            current = directory.identity.read_current(authenticated)
            member = current.memberships[0]
            return SessionScope.model_validate(
                {
                    **selected,
                    "membership_id": member.membership_id,
                    "position_id": member.position_id,
                    "organization_id": member.organization_id,
                    "policy_version": current.policy_version,
                }
            )
        return directory.identity.session_view(authenticated).current_scope

    def direct(request: Request, resource: UUID, action: str):
        authenticated = directory.identity.authenticate(request, directory.credentials(request))
        return directory.identity.check_authorization(
            directory.identity.read_current(authenticated),
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=directory.organization,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR07",
            ),
            directory.store.read_identity,
        )

    adapter = ModelExportRunAuthority(
        runtime_engine,
        directory.registry,
        directory.identity,
        current_scope,
        directory.collection,
        directory.revalidate,
    )
    install_runtime(
        cast(FastAPI, directory.client.app),
        directory.worker.runs,
        directory.authorize,
        CursorCodec(SecretStr(str(uuid4())), 3600),
        lambda request: (None, []),
        source_authorities=(adapter,),
        direct_decision=direct,
    )
    page = directory.client.get("/api/v1/models")
    assert page.status_code == 200, page.text
    body = directory.export_body(page.json()["as_of"])
    body["expected_scope_version"] = selected["scope_version"]
    created = directory.client.post(
        "/api/v1/models/export",
        json=body,
        headers={**headers, "Idempotency-Key": "SIMULATED-session-export"},
    )
    assert created.status_code == 202, created.text

    def worker_authority(connection: Connection, authority: ExportAuthority) -> list[UUID]:
        proof = ModelExportAuthorityStore().read(
            connection, authority.environment_id, authority.organization_id, authority.export_id
        )
        assert proof is not None
        return revalidate_export_authority(connection, directory.store, directory.identity, proof)

    directory.worker.revalidate = worker_authority
    directory.complete()
    run_id = created.json()["run_id"]
    ready = directory.client.get(f"/api/v1/models/export/{created.json()['export_id']}")
    assert ready.status_code == 200, ready.text
    result_ref = ready.json()["result_ref"]
    run = directory.client.get(f"/api/v1/runs/{run_id}")
    result = directory.client.get(f"/api/v1/results/{result_ref}")
    assert (run.status_code, result.status_code) == (200, 200), (run.text, result.text)
    cancel = directory.client.post(
        f"/api/v1/runs/{run_id}/cancel",
        json={"expected_version": run.json()["version"], "reason": "SIMULATED会话验证"},
        headers={**headers, "Idempotency-Key": "SIMULATED-session-cancel"},
    )
    assert cancel.status_code == 200, cancel.text
    assert directory.client.get("/api/v1/session").json()["current_scope"] == selected
    assert directory.client.get(f"/api/v1/runs/{run_id}").status_code == 200
    selection["expected_scope_version"] = selected["scope_version"]
    changed = directory.client.post(
        "/api/v1/session/scope",
        json=selection,
        headers={**headers, "Idempotency-Key": "SIMULATED-session-scope-change"},
    )
    assert changed.status_code == 200, changed.text
    assert directory.client.get(f"/api/v1/results/{result_ref}").status_code == 200
    original_identity = environment.identity
    second = original_identity.model_copy(
        update={
            "subject": "SIMULATED-second-employee",
            "principal": original_identity.principal.model_copy(update={"principal_id": uuid4()}),
            "memberships": (
                original_identity.memberships[0].model_copy(
                    update={"membership_id": uuid4(), "position_id": uuid4()}
                ),
            ),
            "grants": tuple(
                grant.model_copy(update={"grant_id": uuid4()}) for grant in original_identity.grants
            ),
        }
    )
    environment.store.put_identity(second)
    directory.client.cookies.clear()
    other_headers = {"Authorization": "Bearer " + environment.token(sub=second.subject)}
    other_run = directory.client.get(f"/api/v1/runs/{run_id}", headers=other_headers)
    other_result = directory.client.get(f"/api/v1/results/{result_ref}", headers=other_headers)
    other_cancel = directory.client.post(
        f"/api/v1/runs/{run_id}/cancel",
        headers={**other_headers, "Idempotency-Key": "second-cancel"},
        json={"expected_version": run.json()["version"], "reason": "SIMULATED身份验证"},
    )
    assert (other_run.status_code, other_result.status_code, other_cancel.status_code) == (
        403,
        403,
        403,
    )
    organization = seed_organization(environment, "SIMULATED第二组织")
    second_org = organization.resource_id
    cross_member = second.memberships[0].model_copy(update={"organization_id": second_org})
    cross_grants = tuple(
        item.model_copy(
            update={"grant_id": uuid4(), "organization_id": second_org, "resource_id": second_org}
        )
        for item in original_identity.grants
        if item.action in {"model.create", "model.export"}
    )
    cross = second.model_copy(
        update={
            "subject": "SIMULATED-cross-organization",
            "principal": second.principal.model_copy(update={"principal_id": uuid4()}),
            "memberships": (cross_member,),
            "grants": cross_grants,
        }
    )
    environment.store.put_identity(cross)
    cross_token = environment.token(sub=cross.subject)
    cross_headers = {"Authorization": "Bearer " + cross_token}
    cross_request = Request(
        {"type": "http", "headers": [(b"authorization", cross_headers["Authorization"].encode())]}
    )
    authenticated = directory.identity.authenticate(
        cross_request, directory.credentials(cross_request)
    )
    create_context = directory.identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment.settings.environment_id,
            organization_id=second_org,
            resource_id=second_org,
            action="model.create",
            purpose="SIMULATED-FR07",
        ),
    )
    own_model = directory.registry.create(
        create_context,
        model_input(uuid4(), uuid4(), cross.principal.principal_id),
        "SIMULATED-cross-model",
    )
    own_grant = next(item for item in original_identity.grants if item.action == "model.read")
    cross = cross.model_copy(
        update={
            "policy_version": str(int(cross.policy_version) + 1),
            "grants": (
                *cross.grants,
                own_grant.model_copy(
                    update={
                        "grant_id": uuid4(),
                        "organization_id": second_org,
                        "resource_id": own_model.model_id,
                    }
                ),
            ),
        }
    )
    environment.store.put_identity(cross)
    authenticated = directory.identity.authenticate(
        cross_request, directory.credentials(cross_request)
    )
    own_context = directory.identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment.settings.environment_id,
            organization_id=second_org,
            resource_id=own_model.model_id,
            action="model.read",
            purpose="SIMULATED-FR07",
        ),
    )
    assert directory.registry.get(own_context, own_model.model_id).model_id == own_model.model_id
    cross_run = directory.client.get(f"/api/v1/runs/{run_id}", headers=cross_headers)
    cross_result = directory.client.get(f"/api/v1/results/{result_ref}", headers=cross_headers)
    cross_cancel = directory.client.post(
        f"/api/v1/runs/{run_id}/cancel",
        headers={**cross_headers, "Idempotency-Key": "cross-cancel"},
        json={"expected_version": run.json()["version"], "reason": "SIMULATED组织验证"},
    )
    assert (cross_run.status_code, cross_result.status_code, cross_cancel.status_code) == (
        403,
        403,
        403,
    )
    directory.client.cookies.clear()
    callback = start_browser_login(environment, directory.client)
    assert (
        directory.client.get(
            "/api/v1/auth/callback", params=callback, follow_redirects=False
        ).status_code
        == 303
    )
    csrf = directory.client.cookies["senly_csrf"]
    headers = {"Origin": "https://localhost", "X-CSRF-Token": csrf}
    selection["expected_scope_version"] = None
    refreshed = directory.client.post(
        "/api/v1/session/scope",
        json=selection,
        headers={**headers, "Idempotency-Key": "SIMULATED-refreshed-scope"},
    )
    assert refreshed.status_code == 200, refreshed.text
    assert directory.client.get(f"/api/v1/runs/{run_id}").status_code == 200
    assert directory.client.get(f"/api/v1/results/{result_ref}").status_code == 200


def test_direct_run_without_model_scope(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    grant(environment, directory.application_id, "application.run")
    headers = [(b"authorization", directory.headers["Authorization"].encode())]
    request = Request({"type": "http", "headers": headers})
    context = directory.authorize(request, directory.application_id, "application.run")
    manifests = cast(SimulatedExportManifestProvider, directory.runs.manifests)
    provider = SimulatedManifestProvider(manifests.admissions)
    service = RunService(
        StreamStore(runtime_engine, directory.results, timedelta(hours=1)),
        provider,
        mode="SIMULATED",
    )
    with runtime_engine.begin() as connection:
        created = service.create(
            context,
            CreateRunRequest(
                application_id=directory.application_id,
                manifest_id=directory.manifest_id,
                input=RunInput3(text="", resource_ids=[], variables={"export_id": str(uuid4())}),
                purpose="SIMULATED-FR07",
                deadline_at=datetime.now(UTC) + timedelta(minutes=10),
            ),
            "SIMULATED-normal-run",
            connection=connection,
        )
    run_id, object_id, result_ref = created.run_id, uuid4(), uuid4()
    scope = RunScope(created.environment_id, created.organization_id, run_id)
    with gateway_engine.begin() as connection:
        directory.results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="action",
            object_id=object_id,
            version=1,
            schema_id="urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
            schema_version="1.0.0",
            content={
                "action_id": str(object_id),
                "version": "1",
                "status": "Verified",
                "source_state": "SIMULATED-completed",
                "source_version": "SIMULATED-v1",
                "receipt_refs": ["SIMULATED-receipt"],
                "reconciliation_job_id": None,
            },
        )
    for resource, action in (
        (run_id, "run.read"),
        (run_id, "run.cancel"),
        (object_id, "result.read"),
    ):
        grant(environment, resource, action)

    def direct(request: Request, resource: UUID, action: str):
        authenticated = directory.identity.authenticate(request, directory.credentials(request))
        record = directory.identity.read_current(authenticated)
        return directory.identity.check_authorization(
            record,
            AccessRequest(
                environment_id=created.environment_id,
                organization_id=created.organization_id,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR07",
            ),
            directory.store.read_identity,
        )

    def listing(request: Request):
        return directory.authorize(request, run_id, "run.read"), [run_id]

    adapter = ModelExportRunAuthority(
        runtime_engine,
        directory.registry,
        directory.identity,
        lambda request: None,
        directory.collection,
        directory.revalidate,
    )
    install_runtime(
        cast(FastAPI, directory.client.app),
        service,
        directory.authorize,
        CursorCodec(SecretStr(str(uuid4())), 3600),
        listing,
        source_authorities=(adapter,),
        direct_decision=direct,
    )
    run = directory.client.get(f"/api/v1/runs/{run_id}", headers=directory.headers)
    result = directory.client.get(f"/api/v1/results/{result_ref}", headers=directory.headers)
    cancel = directory.client.post(
        f"/api/v1/runs/{run_id}/cancel",
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-normal-cancel"},
        json={"expected_version": created.version, "reason": "SIMULATED正常取消"},
    )
    assert (run.status_code, result.status_code, cancel.status_code) == (200, 200, 200), (
        run.text,
        result.text,
        cancel.text,
    )
    assert result.json()["result_ref"] == str(result_ref)
    assert cancel.json()["changed"] is True


def test_export_initiator_uses_original_run_without_manual_resource_grants(
    environment: IdentityEnvironment, gateway_engine: Engine, runtime_engine: Engine, engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    membership = environment.identity.memberships[0]
    assert membership.membership_id is not None and membership.position_id is not None
    now = datetime.now(UTC)
    selected = SessionScope(
        scope_id=uuid4(),
        scope_version="1",
        environment_id=environment.settings.environment_id,
        organization_id=directory.organization,
        membership_id=membership.membership_id,
        position_id=membership.position_id,
        purpose="SIMULATED-FR07",
        policy_version="1",
        selected_at=now,
        expires_at=now + timedelta(hours=1),
    )

    def current_scope(request: Request) -> SessionScope:
        directory.identity.authenticate(request, directory.credentials(request))
        return selected

    adapter = ModelExportRunAuthority(
        runtime_engine,
        directory.registry,
        directory.identity,
        current_scope,
        directory.collection,
        directory.revalidate,
    )

    def direct_decision(request: Request, resource: UUID, action: str):
        authenticated = directory.identity.authenticate(request, directory.credentials(request))
        current = directory.identity.read_current(authenticated)
        return directory.identity.check_authorization(
            current,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=directory.organization,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR07",
            ),
            directory.store.read_identity,
        )

    def listing(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        authenticated = directory.identity.authenticate(request, directory.credentials(request))
        current = directory.identity.read_current(authenticated)
        now = datetime.now(UTC)
        run_ids = [
            item.resource_id
            for item in current.grants
            if item.action == "run.read"
            and item.organization_id == directory.organization
            and item.purpose == "SIMULATED-FR07"
            and item.revoked_at is None
            and item.valid_from <= now < item.valid_until
        ]
        if not run_ids:
            return None, []
        return directory.authorize(request, run_ids[0], "run.read"), run_ids

    install_runtime(
        cast(FastAPI, directory.client.app),
        directory.worker.runs,
        directory.authorize,
        CursorCodec(SecretStr(str(uuid4())), 3600),
        listing,
        source_authorities=(adapter,),
        direct_decision=direct_decision,
    )
    model_id = directory.create("SIMULATED原任务权限", "SIMULATED-derived-model")
    page = directory.client.get("/api/v1/models", headers=directory.headers)
    assert page.status_code == 200, page.text
    created = directory.client.post(
        "/api/v1/models/export",
        json=directory.export_body(page.json()["as_of"]),
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-derived-export"},
    )
    assert created.status_code == 202, created.text
    original = created.json()
    directory.complete()
    ready = directory.client.get(
        f"/api/v1/models/export/{original['export_id']}", headers=directory.headers
    )
    assert ready.status_code == 200, ready.text
    result_ref = ready.json()["result_ref"]
    bound = directory.binding(UUID(original["export_id"]))
    run = directory.client.get(f"/api/v1/runs/{original['run_id']}", headers=directory.headers)
    content = directory.client.get(f"/api/v1/results/{result_ref}", headers=directory.headers)
    cancel = directory.client.post(
        f"/api/v1/runs/{original['run_id']}/cancel",
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-derived-cancel"},
        json={"expected_version": str(bound["run_version"]), "reason": "SIMULATED原任务取消核验"},
    )
    assert content.status_code == 200, content.text
    assert (run.status_code, cancel.status_code) == (200, 200), (run.text, cancel.text)
    assert run.json()["execution_state"] == "Succeeded"
    assert content.json()["content"]["export_id"] == original["export_id"]
    assert cancel.json()["changed"] is False
    assert cancel.json()["run"]["version"] == run.json()["version"]
    cookie = str(uuid4())
    expired_at = datetime.now(UTC) - timedelta(seconds=1)
    environment.store.create_session(
        SessionRecord(
            environment_id=environment.settings.environment_id,
            session_digest=hashlib.sha256(cookie.encode()).hexdigest(),
            csrf_digest=hashlib.sha256(str(uuid4()).encode()).hexdigest(),
            principal_id=environment.identity.principal.principal_id,
            issuer=environment.identity.issuer,
            subject=environment.identity.subject,
            client_id=environment.settings.client_id,
            authentication_version=environment.identity.authentication_version,
            created_at=expired_at - timedelta(minutes=1),
            expires_at=expired_at,
            revoked_at=None,
        )
    )
    directory.client.cookies.set("senly_session", cookie)
    expired = directory.client.get(f"/api/v1/runs/{original['run_id']}")
    directory.client.cookies.clear()
    assert expired.status_code == 401
    unrelated = directory.client.get(f"/api/v1/runs/{uuid4()}", headers=directory.headers)
    assert unrelated.status_code == 403
    grant_id = next(
        item.grant_id
        for item in environment.identity.grants
        if item.resource_id == model_id and item.action == "model.read"
    )
    reached = Event()
    proceed = Event()
    connection_identity: list[tuple[int, str]] = []

    def before_execute(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        if "identity.lock_principal" not in statement or reached.is_set():
            return
        cursor.execute("SELECT pg_backend_pid(), current_user")
        connection_identity.append(cursor.fetchone())
        reached.set()
        assert proceed.wait(10)

    event.listen(runtime_engine, "before_cursor_execute", before_execute)
    with ThreadPoolExecutor(max_workers=1) as executor:

        def read_during_revocation() -> int:
            return directory.client.get(
                f"/api/v1/runs/{original['run_id']}", headers=directory.headers
            ).status_code

        pending = executor.submit(read_during_revocation)
        assert reached.wait(10)
        request_pid, request_role = connection_identity[0]
        assert request_role == "senly_c03_runtime"
        with engine.begin() as connection:
            blocker = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
            directory.registry.set_scope(
                connection, environment.settings.environment_id, directory.organization
            )
            connection.execute(
                text(
                    "SELECT principal_id FROM identity.principal WHERE environment_id=:environment "
                    "AND principal_id=:principal FOR UPDATE"
                ),
                {
                    "environment": environment.settings.environment_id,
                    "principal": directory.principal,
                },
            ).scalar_one()
            connection.execute(
                text("UPDATE identity.resource_grant SET revoked_at=now() WHERE grant_id=:grant"),
                {"grant": grant_id},
            )
            proceed.set()
            observed = False
            for _ in range(100):
                with engine.connect() as observer:
                    observed = observer.execute(
                        text("SELECT :blocker=ANY(pg_blocking_pids(:request_pid))"),
                        {"blocker": blocker, "request_pid": request_pid},
                    ).scalar_one()
                if observed:
                    break
                Event().wait(0.05)
            assert observed and not pending.done(), (
                observed,
                pending.result() if pending.done() else None,
            )
        assert pending.result(timeout=10) == 403
    event.remove(runtime_engine, "before_cursor_execute", before_execute)
    directory.revoke(model_id)
    revoked_run = directory.client.get(
        f"/api/v1/runs/{original['run_id']}", headers=directory.headers
    )
    revoked_result = directory.client.get(
        f"/api/v1/results/{result_ref}", headers=directory.headers
    )
    revoked_cancel = directory.client.post(
        f"/api/v1/runs/{original['run_id']}/cancel",
        headers={**directory.headers, "Idempotency-Key": "SIMULATED-revoked-cancel"},
        json={"expected_version": str(bound["run_version"]), "reason": "SIMULATED撤权核验"},
    )
    assert (revoked_run.status_code, revoked_result.status_code, revoked_cancel.status_code) == (
        403,
        403,
        403,
    )
