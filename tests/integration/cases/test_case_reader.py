import json
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from joserfc.jwk import RSAKey
from senly.cases.reader import CaseReader, install_case_reads
from senly.contracts.case_models import CaseView
from senly.contracts.registry import SchemaRegistry
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from sqlalchemy import MetaData, Table, create_engine
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from tests.integration.cases.test_case_migration import case_database
from tests.security.test_request_identity import (
    IdentityEnvironment,
    create_environment,
    start_browser_login,
)

__all__ = ["case_database"]
ROOT = Path(__file__).resolve().parents[3]


@dataclass
class CaseReadEnvironment:
    identity: IdentityEnvironment
    client: TestClient
    case_id: UUID
    item_id: UUID
    handoff_id: UUID
    reader: CaseReader

    def headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer " + self.identity.token()}


@pytest.fixture
def case_read_environment(
    case_database: Engine, monkeypatch: pytest.MonkeyPatch
) -> Iterator[CaseReadEnvironment]:
    role_name = "senly_fr30_reader_identity_" + uuid4().hex
    with case_database.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE ROLE {role_name} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
        )
        connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA identity TO {role_name}")
        connection.exec_driver_sql(
            f"GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA identity TO {role_name}"
        )
        connection.exec_driver_sql(
            "GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid,text,text) "
            f"TO {role_name}"
        )
    monkeypatch.setenv(
        "SENLY_IDENTITY_DATABASE_URL",
        case_database.url.set(username=role_name).render_as_string(hide_password=False),
    )
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    scenario = cast(
        Generator[IdentityEnvironment, None, None], create_environment(key, use_postgres=True)
    )
    identity = next(scenario)
    original = identity.identity
    case_id, item_id, handoff_id = uuid4(), uuid4(), uuid4()
    actions = ((case_id, "case.read"), (item_id, "work_item.read"), (handoff_id, "handoff.read"))
    identity.identity = original.model_copy(
        update={
            "grants": tuple(
                original.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": resource,
                        "action": action,
                        "purpose": "SIMULATED-FR30",
                    }
                )
                for resource, action in actions
            ),
            "policy_version": "2",
        }
    )
    identity.store.put_identity(identity.identity)
    now = datetime.now(UTC)
    scope = {
        "environment_id": original.environment_id,
        "organization_id": original.memberships[0].organization_id,
        "created_at": now,
        "updated_at": now,
        "created_by": original.principal.principal_id,
        "version": 1,
    }
    owner = original.principal.principal_id
    metadata = MetaData(schema="cases")
    tables = {
        name: Table(name, metadata, autoload_with=case_database)
        for name in ("business_case", "work_item", "handoff")
    }
    with case_database.begin() as connection:
        connection.execute(
            tables["business_case"]
            .insert()
            .values(
                **scope,
                case_id=case_id,
                case_type="SIMULATED-coordination",
                business_key=str(uuid4()),
                title="SIMULATED当前事项",
                purpose="SIMULATED-FR30",
                owner_id=owner,
                status="AwaitingReceipt",
                priority="Normal",
                deadline_at=now + timedelta(hours=1),
                authority="PLATFORM_CASE",
                business_state={
                    "authority": "PLATFORM_CASE",
                    "object_id": str(case_id),
                    "state": "AwaitingReceipt",
                    "version": "1",
                    "evidence_refs": ["urn:senly:simulation:case-read:1"],
                    "not_applicable_reason": None,
                },
                completion_rule_id=uuid4(),
                rule_version=1,
                source_refs=["urn:senly:simulation:case-read:1"],
            )
        )
        connection.execute(
            tables["work_item"]
            .insert()
            .values(
                **scope,
                work_item_id=item_id,
                case_id=case_id,
                owner_id=owner,
                title="SIMULATED岗位处理",
                status="AwaitingReceipt",
                required=True,
                deadline_at=now + timedelta(hours=1),
            )
        )
        connection.execute(
            tables["handoff"]
            .insert()
            .values(
                **scope,
                handoff_id=handoff_id,
                case_id=case_id,
                sender_id=owner,
                receiver_id=owner,
                receiver_role="SIMULATED接收岗位",
                scope_ref=uuid4(),
                deadline_at=now + timedelta(hours=1),
                status="AwaitingReceipt",
                reason="SIMULATED核查原资料",
                result_refs=["urn:senly:simulation:case-read:1"],
            )
        )
    role = create_engine(case_database.url.set(username="senly_fr30_cases"), hide_parameters=True)
    client = identity.client()
    application = cast(FastAPI, client.app)
    authority = cast(IdentityService, application.state.identity_service)
    documents = {
        path.name: json.loads(path.read_text())
        for path in (ROOT / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    schemas = SchemaRegistry(
        documents["cases.schema.json"],
        [document for name, document in documents.items() if name != "cases.schema.json"],
    )
    reader = CaseReader(role, cast(PostgresIdentityStore, identity.store), authority, schemas)

    def authorize(
        request: Request,
        resource_id: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated = authority.authenticate(request, credentials)
        context = authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=original.environment_id,
                organization_id=original.memberships[0].organization_id,
                resource_id=resource_id,
                action=action,
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    install_case_reads(application, reader, authorize)
    try:
        yield CaseReadEnvironment(identity, client, case_id, item_id, handoff_id, reader)
    finally:
        client.close()
        role.dispose()
        scenario.close()


def test_case_detail_reads_current_records_through_actual_http(
    case_read_environment: CaseReadEnvironment,
) -> None:
    environment = case_read_environment
    for name, resource, key in (
        ("cases", environment.case_id, "case_id"),
        ("work-items", environment.item_id, "work_item_id"),
        ("handoffs", environment.handoff_id, "handoff_id"),
    ):
        response = environment.client.get(
            f"/api/v1/{name}/{resource}", headers=environment.headers()
        )
        assert response.status_code == 200, response.text
        assert response.json()[key] == str(resource)
        assert response.headers["ETag"] == '"1"'
        assert response.json()["version"] == "1"
        assert "business_key" not in response.json()
        assert "rule_version" not in response.json()
        assert response.headers["Cache-Control"] == "no-store"
    assert (
        environment.client.get(
            f"/api/v1/cases/{environment.case_id}", headers=environment.headers()
        ).json()["run_ids"]
        == []
    )


def test_case_detail_rejects_anonymous_unknown_resource_and_current_revocation(
    case_read_environment: CaseReadEnvironment,
) -> None:
    environment = case_read_environment
    path = f"/api/v1/cases/{environment.case_id}"
    assert environment.client.get(path).status_code == 401
    assert (
        environment.client.get(
            "/api/v1/cases/" + str(uuid4()), headers=environment.headers()
        ).status_code
        == 403
    )
    current = environment.identity.identity
    environment.identity.store.put_identity(
        current.model_copy(update={"grants": (), "policy_version": "3"})
    )
    assert environment.client.get(path, headers=environment.headers()).status_code == 403


def test_case_reader_requires_restricted_database_identity(
    case_read_environment: CaseReadEnvironment,
    case_database: Engine,
) -> None:
    reader = case_read_environment.reader
    with pytest.raises(PermissionError, match="受限PostgreSQL"):
        CaseReader(case_database, reader.store, reader.authority, reader.schemas)


@pytest.mark.parametrize("revocation", ["association", "token", "session"])
def test_case_read_revalidates_original_authentication_inside_transaction(
    case_read_environment: CaseReadEnvironment,
    revocation: str,
) -> None:
    environment = case_read_environment
    authority = environment.reader.authority
    store = environment.reader.store
    request = Request({"type": "http", "headers": []})
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=environment.identity.token()
    )
    if revocation == "session":
        callback = start_browser_login(environment.identity, environment.client)
        assert (
            environment.client.get(
                "/api/v1/auth/callback", params=callback, follow_redirects=False
            ).status_code
            == 303
        )
        assert environment.client.get(f"/api/v1/cases/{environment.case_id}").status_code == 200
        cookie = environment.client.cookies["senly_session"]
        request = Request(
            {
                "type": "http",
                "headers": [
                    (b"cookie", ("senly_session=" + cookie).encode("ascii")),
                ],
            }
        )
        authenticated = authority.authenticate(request, None)
    else:
        authenticated = authority.authenticate(request, credentials)
    current = environment.identity.identity
    context = authority.authorize(
        authenticated,
        AccessRequest(
            environment_id=current.environment_id,
            organization_id=current.memberships[0].organization_id,
            resource_id=environment.case_id,
            action="case.read",
            purpose="SIMULATED-FR30",
        ),
    )
    result = environment.reader.get("cases", environment.case_id, authenticated, context)
    assert isinstance(result, CaseView)
    assert result.case_id == environment.case_id
    if revocation == "association":
        with store.transaction() as connection:
            connection.execute(
                store.external_identity.update()
                .where(
                    store.external_identity.c.environment_id == current.environment_id,
                    store.external_identity.c.issuer == authenticated.issuer,
                    store.external_identity.c.external_subject == authenticated.subject,
                )
                .values(enabled=False)
            )
    elif revocation == "token":
        assert authenticated.token_id is not None
        store.revoke_token(authenticated.issuer, authenticated.token_id)
    else:
        assert authenticated.session_digest is not None
        store.revoke_session(authenticated.session_digest)
    with pytest.raises(IdentityFailure):
        environment.reader.get("cases", environment.case_id, authenticated, context)
