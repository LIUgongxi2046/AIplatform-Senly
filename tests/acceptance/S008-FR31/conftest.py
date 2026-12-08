import json
import os
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.assets import revisions as installed_assets
from senly.assets.api import install_assets
from senly.assets.revisions import AssetService
from senly.contracts.registry import SchemaRegistry
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.runtime.cursors import CursorCodec
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from starlette.testclient import TestClient

from tests.security.test_request_identity import IdentityEnvironment, environment, signing_key

__all__ = ["environment", "signing_key"]


@pytest.fixture
def asset_engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_FR31_DATABASE_URL"], hide_parameters=True)
    with database.connect() as connection:
        role = connection.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one()
        assert not any(role)
    yield database
    database.dispose()


@pytest.fixture
def asset_client(environment: IdentityEnvironment, asset_engine: Engine) -> Iterator[TestClient]:
    package_root = os.environ.get("SENLY_FR31_PACKAGE_ROOT")
    if package_root is not None:
        module_path = Path(installed_assets.__file__).resolve()
        assert module_path.is_relative_to(Path(package_root).resolve())
    root = Path(__file__).resolve().parents[3] / "design/lld"
    names = (
        "shared",
        "tools",
        "core",
        "native",
        "runtime",
        "cases",
        "opportunities",
        "assets",
        "catalog",
        "knowledge",
        "capabilities",
        "data",
        "personal",
        "quality",
        "governance",
        "governance-upgrade-v1.8.0",
        "value",
        "identity",
        "metering",
    )
    documents = {name: json.loads((root / (name + ".schema.json")).read_text()) for name in names}
    schemas = SchemaRegistry(
        documents["catalog"],
        [document for name, document in documents.items() if name != "catalog"],
    )
    client = environment.client()
    application = cast(FastAPI, client.app)
    identity = cast(IdentityService, application.state.identity_service)
    organization = environment.identity.memberships[0].organization_id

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
                purpose="SIMULATED-FR31",
            ),
        )

    def authorize_in_transaction(
        request: Request,
        connection: Connection,
        context: TrustedExecutionContext,
        resource: UUID,
        action: str,
    ) -> TrustedExecutionContext:
        current = authorize(request, resource, action)
        if isinstance(environment.store, PostgresIdentityStore):
            scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
            credentials = HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
            authenticated = identity.authenticate(request, credentials)
            require_current_authorization(
                connection,
                environment.store,
                identity,
                current,
                resource,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
        return current

    def authority(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> TrustedExecutionContext:
        request = Request({"type": "http", "headers": []})
        token = environment.token()
        request.scope["headers"] = [(b"authorization", ("Bearer " + token).encode())]
        return authorize_in_transaction(request, connection, context, resource, action)

    application.state.asset_transaction_authority = authorize_in_transaction
    service = AssetService(asset_engine, schemas, authority)
    application.state.asset_service = service
    install_assets(
        application,
        service,
        authorize,
        lambda request, action: authorize(request, organization, action),
        CursorCodec(SecretStr(secrets.token_urlsafe(48)), 3600),
        authorize_in_transaction=authorize_in_transaction,
    )
    yield client
    client.close()
