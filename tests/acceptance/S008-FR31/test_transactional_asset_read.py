import json
import os
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import psycopg.errors
import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.assets.api import TransactionAuthority
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService, scope
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.service import IdentityService
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from test_asset_revisions import create_revision, grant_permissions, publish_revision

from tests.security.test_request_identity import IdentityEnvironment


def test_published_asset_and_dependency_remain_locked_in_caller_transaction(
    environment: IdentityEnvironment, asset_client: TestClient, asset_engine: Engine
) -> None:
    headers, dependency, _ = create_revision(environment, asset_client)
    publish_revision(asset_client, headers, dependency)
    grant_permissions(environment, UUID(dependency["asset_id"]), ("asset_revision.read",))
    headers, revision, content = create_revision(environment, asset_client)
    dependencies = [{"resource_id": dependency["asset_id"], "version": "1"}]
    published = publish_revision(asset_client, headers, revision, dependencies)
    identity = cast(IdentityService, cast(FastAPI, asset_client.app).state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    request = Request({"type": "http", "headers": []})

    def authority(resource: UUID) -> TrustedExecutionContext:
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token())
        return identity.authorize(
            identity.authenticate(request, credentials),
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization,
                resource_id=resource,
                action="asset_revision.read",
                purpose="SIMULATED-FR31",
            ),
        )

    schema_root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in schema_root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    catalog = next(
        document for document in documents if document.get("$id") == "urn:senly:lld:catalog:1.0.0"
    )
    registry = SchemaRegistry(
        catalog, [document for document in documents if document is not catalog]
    )
    transaction_authority = cast(
        TransactionAuthority,
        cast(FastAPI, asset_client.app).state.asset_transaction_authority,
    )

    def current_authority(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> TrustedExecutionContext:
        current_request = Request(
            {
                "type": "http",
                "headers": [(b"authorization", ("Bearer " + environment.token()).encode())],
            }
        )
        return transaction_authority(current_request, connection, context, resource, action)

    service = AssetService(asset_engine, registry, current_authority)
    revision_id = UUID(revision["asset_revision_id"])
    context = authority(revision_id)
    with asset_engine.connect() as connection:
        with pytest.raises(ValueError, match="当前事务"):
            service.read_published_in_transaction(
                connection, context, revision_id, "SEPARATION_POLICY"
            )
    with asset_engine.begin() as connection:
        scope(connection, context)
        result = service.read_published_in_transaction(
            connection, context, revision_id, "SEPARATION_POLICY"
        )
        assert result.revision.model_dump(mode="json") == published
        assert result.content.model_dump(mode="json") == content
        for locked_id in (revision_id, UUID(dependency["asset_revision_id"])):
            with pytest.raises(DBAPIError) as blocked, asset_engine.begin() as other:
                scope(other, context)
                other.execute(text("SET LOCAL lock_timeout='250ms'"))
                other.execute(
                    text(
                        "UPDATE assets.revision SET version=version+1 "
                        "WHERE asset_revision_id=:revision_id"
                    ),
                    {"revision_id": locked_id},
                )
            assert isinstance(blocked.value.orig, psycopg.errors.LockNotAvailable)
    with asset_engine.begin() as connection:
        scope(connection, context.model_copy(update={"organization_id": UUID(int=0)}))
        with pytest.raises(AssetFailure, match="事务范围"):
            service.read_published_in_transaction(
                connection, context, revision_id, "SEPARATION_POLICY"
            )
    with asset_engine.begin() as connection:
        scope(connection, context)
        with pytest.raises(AssetFailure, match="类别"):
            service.read_published_in_transaction(
                connection, context, revision_id, "PERMISSION_SET"
            )


def test_shared_lock_role_cannot_change_asset_revision(
    environment: IdentityEnvironment, asset_client: TestClient, asset_engine: Engine
) -> None:
    headers, revision, _ = create_revision(environment, asset_client)
    publish_revision(asset_client, headers, revision)
    revision_id = UUID(revision["asset_revision_id"])
    organization = environment.identity.memberships[0].organization_id
    settings = {
        "environment": str(environment.settings.environment_id),
        "organization": str(organization),
    }
    set_scope = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    admin_url = make_url(os.environ["SENLY_TEST_DATABASE_URL"])
    admin = create_engine(admin_url, hide_parameters=True)
    role = "senly_read_" + uuid4().hex
    with admin.begin() as connection:
        connection.execute(text(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOINHERIT NOBYPASSRLS"))
        connection.execute(text(f"GRANT USAGE ON SCHEMA assets TO {role}"))
        connection.execute(
            text(f"GRANT SELECT ON assets.revision,assets.content,assets.validation TO {role}")
        )
        connection.execute(text(f"GRANT UPDATE(asset_id) ON assets.revision TO {role}"))
    reader = create_engine(admin_url.set(username=role), hide_parameters=True)
    try:
        with reader.begin() as connection:
            connection.execute(set_scope, settings)
            assert (
                connection.scalar(
                    text(
                        "SELECT asset_revision_id FROM assets.revision "
                        "WHERE asset_revision_id=:revision FOR SHARE"
                    ),
                    {"revision": revision_id},
                )
                == revision_id
            )
            with pytest.raises(DBAPIError) as blocked, asset_engine.begin() as other:
                other.execute(set_scope, settings)
                other.execute(text("SET LOCAL lock_timeout='250ms'"))
                other.execute(
                    text(
                        "UPDATE assets.revision SET version=version+1 "
                        "WHERE asset_revision_id=:revision"
                    ),
                    {"revision": revision_id},
                )
            assert isinstance(blocked.value.orig, psycopg.errors.LockNotAvailable)
        with pytest.raises(DBAPIError), reader.begin() as connection:
            connection.execute(set_scope, settings)
            connection.execute(
                text(
                    "UPDATE assets.revision SET asset_id=gen_random_uuid() "
                    "WHERE asset_revision_id=:revision"
                ),
                {"revision": revision_id},
            )
        with pytest.raises(DBAPIError) as denied, reader.begin() as connection:
            connection.execute(set_scope, settings)
            connection.execute(
                text(
                    "UPDATE assets.revision SET version=version+1 WHERE asset_revision_id=:revision"
                ),
                {"revision": revision_id},
            )
        assert isinstance(denied.value.orig, psycopg.errors.InsufficientPrivilege)
    finally:
        reader.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP OWNED BY {role}"))
            connection.execute(text(f"DROP ROLE {role}"))
        admin.dispose()
