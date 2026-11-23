import os
import time
from datetime import timedelta
from typing import TypedDict, cast
from uuid import UUID

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from psycopg.errors import LockNotAvailable
from senly.assets.errors import AssetFailure
from senly.assets.model_verification import verify_model_input_sources
from senly.assets.revisions import scope
from senly.content.errors import ContentFailure
from senly.content.simulation import (
    SimulatedSourceAuthority,
    read_simulated_source,
    register_simulated_source,
)
from senly.contracts.capability_models import ModelVerificationInputDefinition
from senly.contracts.catalog_models import AssetContentView
from senly.identity.models import AccessRequest
from senly.identity.service import IdentityService
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from test_asset_revisions import create_revision

from tests.engineering.test_model_verification_assets import verification_contents
from tests.security.test_request_identity import IdentityEnvironment


class SourceRegistration(TypedDict):
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    authority: SimulatedSourceAuthority
    policy_id: UUID
    policy_version: int
    source_ref: str


@pytest.mark.parametrize(
    "change", ("license", "retention", "acl", "current", "policy", "content", "expiry")
)
def test_model_input_requires_licensed_current_source_for_original_content(
    environment: IdentityEnvironment, asset_client: TestClient, change: str
) -> None:
    record = environment.identity
    _, payload = verification_contents(
        record.environment_id,
        record.memberships[0].organization_id,
        record.principal.principal_id,
        "SIMULATED-FR31",
    )
    _, revision, saved = create_revision(
        environment,
        asset_client,
        {"kind": "MODEL_VERIFICATION_INPUT", "schema_version": "1.0.0", "content": payload},
    )
    source = AssetContentView.model_validate(saved)
    definition = ModelVerificationInputDefinition.model_validate(payload)
    binding = definition.source_bindings[0]
    authority = SimulatedSourceAuthority(
        source_id=binding.source_id,
        source_version=binding.source_version,
        license_ref=binding.license_ref,
        retention_policy_id=binding.retention_policy_id,
        acl_version=int(binding.acl_version),
        purpose=definition.purpose,
        max_bytes=100000,
        max_pages=10,
    )
    administrator = create_engine(
        os.environ["SENLY_MODEL_SOURCE_ADMIN_DATABASE_URL"], hide_parameters=True
    )
    gateway = create_engine(os.environ["SENLY_MODEL_SOURCE_DATABASE_URL"], hide_parameters=True)
    try:
        parameters: SourceRegistration = {
            "environment_id": record.environment_id,
            "organization_id": record.memberships[0].organization_id,
            "principal_id": record.principal.principal_id,
            "authority": authority,
            "policy_id": binding.source_policy_ref,
            "policy_version": int(binding.source_policy_version),
            "source_ref": f"urn:senly:asset-content:{source.content_id}",
        }
        registered = register_simulated_source(
            administrator,
            **parameters,
            validity=timedelta(seconds=2) if change == "expiry" else timedelta(minutes=10),
        )
        assert read_simulated_source(administrator, **parameters) == registered
        service = cast(IdentityService, cast(FastAPI, asset_client.app).state.identity_service)
        request = Request({"type": "http", "headers": []})
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token())
        context = service.authorize(
            service.authenticate(request, credentials),
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=record.memberships[0].organization_id,
                resource_id=UUID(revision["asset_revision_id"]),
                action="asset_revision.read",
                purpose=definition.purpose,
            ),
        )
        with gateway.begin() as connection:
            assert connection.scalar(text("SELECT current_user")) == "senly_fr07_gateway"
            assert connection.execute(
                text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one() == (False, False)
            scope(connection, context)
            verify_model_input_sources(connection, context, source)
            if change == "license":
                for statement, target in (
                    (
                        "UPDATE content.source_license SET revoked_at=statement_timestamp() "
                        "WHERE license_ref=:target",
                        binding.license_ref,
                    ),
                    (
                        "UPDATE content.retention_rule SET revoked_at=statement_timestamp() "
                        "WHERE retention_policy_id=:target",
                        binding.retention_policy_id,
                    ),
                    (
                        "UPDATE content.source_acl SET revoked_at=statement_timestamp() "
                        "WHERE source_id=:target",
                        binding.source_id,
                    ),
                    (
                        "UPDATE content.source_current SET active=false,revision=revision+1 "
                        "WHERE source_id=:target",
                        binding.source_id,
                    ),
                    (
                        "UPDATE content.source_policy SET revoked_at=statement_timestamp() "
                        "WHERE policy_id=:target",
                        binding.source_policy_ref,
                    ),
                ):
                    with pytest.raises(DBAPIError) as blocked, administrator.begin() as writer:
                        scope(writer, context)
                        writer.execute(text("SET LOCAL lock_timeout='250ms'"))
                        writer.execute(text(statement), {"target": target})
                    assert isinstance(blocked.value.orig, LockNotAvailable)
            if change == "policy":
                registration_writer = create_engine(
                    os.environ["SENLY_MODEL_SOURCE_ADMIN_DATABASE_URL"],
                    hide_parameters=True,
                    connect_args={"options": "-c lock_timeout=250ms"},
                )
                try:
                    with pytest.raises(DBAPIError) as blocked:
                        register_simulated_source(registration_writer, **parameters)
                    assert isinstance(blocked.value.orig, LockNotAvailable)
                finally:
                    registration_writer.dispose()
        if change == "content":
            _, _, other = create_revision(
                environment,
                asset_client,
                {"kind": "MODEL_VERIFICATION_INPUT", "schema_version": "1.0.0", "content": payload},
            )
            source = AssetContentView.model_validate(other)
        elif change == "expiry":
            time.sleep(2.1)
        else:
            statements = {
                "license": "UPDATE content.source_license SET revoked_at=statement_timestamp() "
                "WHERE license_ref=:target",
                "retention": "UPDATE content.retention_rule SET revoked_at=statement_timestamp() "
                "WHERE retention_policy_id=:target",
                "acl": "UPDATE content.source_acl SET revoked_at=statement_timestamp() "
                "WHERE source_id=:target",
                "current": "UPDATE content.source_current SET active=false,revision=revision+1 "
                "WHERE source_id=:target",
                "policy": "UPDATE content.source_policy SET revoked_at=statement_timestamp() "
                "WHERE policy_id=:target",
            }
            targets = {
                "license": binding.license_ref,
                "retention": binding.retention_policy_id,
                "acl": binding.source_id,
                "current": binding.source_id,
                "policy": binding.source_policy_ref,
            }
            with administrator.begin() as connection:
                scope(connection, context)
                assert (
                    connection.execute(
                        text(statements[change]), {"target": targets[change]}
                    ).rowcount
                    == 1
                )
        with pytest.raises((AssetFailure, ContentFailure)), gateway.begin() as connection:
            scope(connection, context)
            verify_model_input_sources(connection, context, source)
    finally:
        gateway.dispose()
        administrator.dispose()
