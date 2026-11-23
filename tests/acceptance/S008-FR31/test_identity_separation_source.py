import json
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.assets.api import TransactionAuthority
from senly.assets.revisions import AssetService, scope
from senly.contracts.registry import SchemaRegistry
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.separation import AssetSeparationPolicySource
from senly.identity.service import IdentityService
from sqlalchemy.engine import Connection, Engine
from starlette.testclient import TestClient
from test_asset_revisions import create_revision, grant_permissions, publish_revision

from tests.security.test_request_identity import IdentityEnvironment


def test_current_employee_policy_read_and_revocation(
    environment: IdentityEnvironment, asset_client: TestClient, asset_engine: Engine
) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    headers, revision, _ = create_revision(environment, asset_client)
    published = publish_revision(asset_client, headers, revision)
    policy_ref = UUID(revision["asset_revision_id"])
    resource = uuid4()
    grant_permissions(environment, resource, ("resource_authorization.approve",))
    authority = cast(IdentityService, cast(FastAPI, asset_client.app).state.identity_service)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token())
    identity = authority.authenticate(Request({"type": "http", "headers": []}), credentials)
    organization = environment.identity.memberships[0].organization_id

    def authorize(target: UUID, action: str) -> TrustedExecutionContext:
        return authority.authorize(
            identity,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization,
                resource_id=target,
                action=action,
                purpose="SIMULATED-FR31",
            ),
        )

    context = authorize(resource, "resource_authorization.approve")
    root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    catalog = next(item for item in documents if item.get("$id") == "urn:senly:lld:catalog:1.0.0")
    schemas = SchemaRegistry(catalog, [item for item in documents if item is not catalog])
    transaction_authority = cast(
        TransactionAuthority,
        cast(FastAPI, asset_client.app).state.asset_transaction_authority,
    )

    def current_authority(
        connection: Connection, current: TrustedExecutionContext, target: UUID, action: str
    ) -> TrustedExecutionContext:
        current_request = Request(
            {
                "type": "http",
                "headers": [(b"authorization", ("Bearer " + environment.token()).encode())],
            }
        )
        return transaction_authority(current_request, connection, current, target, action)

    assets = AssetService(asset_engine, schemas, current_authority)
    source = AssetSeparationPolicySource(assets, authority, "SIMULATED")
    with environment.store.transaction() as connection:
        scope(connection, context)
        result = source.read(connection, context, policy_ref, identity)
        assert result is not None
        assert result.policy_version == published["version"]
        assert result.source_ref == str(policy_ref)
    record = environment.identity
    environment.store.put_identity(
        record.model_copy(
            update={
                "policy_version": str(int(record.policy_version) + 1),
                "grants": tuple(
                    grant
                    for grant in record.grants
                    if not (
                        grant.resource_id == policy_ref and grant.action == "asset_revision.read"
                    )
                ),
            }
        )
    )
    with pytest.raises(IdentityFailure, match="未经授权") as denied:
        with environment.store.transaction() as connection:
            scope(connection, context)
            source.read(connection, context, policy_ref, identity)
    assert denied.value.code == "RESOURCE_ACCESS_DENIED"
