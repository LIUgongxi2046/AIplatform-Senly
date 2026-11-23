from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.context.models import DataProcessingPolicyInput
from senly.context.service import Context, ContextFailure
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from sqlalchemy.engine import Connection, Engine
from test_model_api import grant
from test_model_directory_export import Directory
from test_model_directory_export import runtime_engine as runtime_engine

from tests.security.test_request_identity import IdentityEnvironment


def test_current_policy_requires_current_identity_and_matching_configuration(
    environment: IdentityEnvironment, engine: Engine, gateway_engine: Engine, runtime_engine: Engine
) -> None:
    directory = Directory(environment, gateway_engine, runtime_engine)
    grant(environment, directory.organization, "context.policy.write")
    grant(environment, directory.organization, "context.policy.read")
    app = directory.client.app
    assert isinstance(app, FastAPI)
    identity = app.state.identity_service
    assert isinstance(identity, IdentityService)
    assert isinstance(environment.store, PostgresIdentityStore)
    store = environment.store
    token = environment.token()
    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
    )

    def authority(action: str) -> TrustedExecutionContext:
        return identity.authorize(
            authenticated,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=directory.organization,
                resource_id=directory.organization,
                action=action,
                purpose="SIMULATED-FR07",
            ),
        )

    now = datetime.now(UTC)
    retention = RetentionPolicy(
        environment_id=environment.settings.environment_id,
        organization_id=directory.organization,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-policy-test",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    service = Context(
        engine, AuditStore(directory.schemas), SimulatedRetentionPolicySource((retention,))
    )
    body = DataProcessingPolicyInput(
        processing_region="SIMULATED区域",
        provider="SIMULATED提供方",
        task_retention="90天",
        audit_retention="365天",
        personal_memory="不保存",
        export_permission="授权人员",
        effective_version="SIMULATED-policy-1",
        frozen_retention="按政策保留",
        export_record="记录授权",
        region_policy_version="SIMULATED-region-1",
    )

    def revalidate(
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
            authenticated_identity=authenticated,
        )

    read_context = authority("context.policy.read")
    with gateway_engine.begin() as connection:
        with pytest.raises(ContextFailure, match="尚未登记"):
            service.read_current_policy_in_transaction(
                connection, read_context, uuid4(), body.provider, body.processing_region, revalidate
            )
    saved = service.save_policy(authority("context.policy.write"), body, "SIMULATED-policy-create")
    with gateway_engine.begin() as connection:
        observed = service.read_current_policy_in_transaction(
            connection,
            read_context,
            saved.policy_id,
            body.provider,
            body.processing_region,
            revalidate,
        )
        assert observed == saved
    with gateway_engine.begin() as connection:
        with pytest.raises(ContextFailure, match="不一致"):
            service.read_current_policy_in_transaction(
                connection,
                read_context,
                saved.policy_id,
                "其他提供方",
                body.processing_region,
                revalidate,
            )
