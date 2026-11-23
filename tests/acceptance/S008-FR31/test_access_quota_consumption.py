import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.assets.api import TransactionAuthority
from senly.assets.errors import AssetFailure
from senly.assets.quota_policy import read_access_quota_policy_in_transaction
from senly.assets.revisions import AssetService, scope
from senly.contracts.capability_models import GrantRequestDefinition
from senly.contracts.metering_models import BudgetApprovalInput, BudgetScopeInput, BudgetScopeView
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.approval import BudgetApprovalService
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine
from starlette.testclient import TestClient
from test_asset_revisions import create_revision, grant_permissions, publish_revision

from tests.engineering.test_access_quota_policy import quota_policy
from tests.security.test_request_identity import IdentityEnvironment


@pytest.fixture
def budget_engine() -> Iterator[Engine]:
    engine = create_engine(os.environ["SENLY_MODEL_SOURCE_DATABASE_URL"], hide_parameters=True)
    yield engine
    engine.dispose()


def test_published_quota_uses_current_approved_budget_and_asset_authority(
    environment: IdentityEnvironment, asset_client: TestClient, budget_engine: Engine
) -> None:
    application = cast(FastAPI, asset_client.app)
    identity = cast(IdentityService, application.state.identity_service)
    store = cast(PostgresIdentityStore, environment.store)
    organization = environment.identity.memberships[0].organization_id
    transaction_authority = cast(
        TransactionAuthority, application.state.asset_transaction_authority
    )
    assets = cast(AssetService, application.state.asset_service)
    evidence_headers, evidence_revision, evidence_content = create_revision(
        environment, asset_client
    )
    publish_revision(asset_client, evidence_headers, evidence_revision)

    def request() -> Request:
        return Request(
            {
                "type": "http",
                "headers": [(b"authorization", ("Bearer " + environment.token()).encode())],
            }
        )

    def authority(resource: UUID, action: str) -> TrustedExecutionContext:
        authenticated = identity.authenticate(
            request(),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
        )
        return identity.authorize(
            authenticated,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization,
                resource_id=resource,
                action=action,
                purpose="SIMULATED-FR31",
            ),
        )

    def current_asset(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> TrustedExecutionContext:
        return transaction_authority(request(), connection, context, resource, action)

    def budget_authority(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> None:
        authenticated = identity.authenticate(
            request(),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
        )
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

    budgets = BudgetApprovalService(budget_engine, budget_authority)
    grant_permissions(environment, organization, ("budget_scope.create",))
    now = datetime.now(UTC)
    created = budgets.create(
        authority(organization, "budget_scope.create"),
        BudgetScopeInput.model_validate(
            {
                "parent_scope_id": None,
                "scope_kind": "ORGANIZATION",
                "subject_ref": str(organization),
                "currency": "CNY",
                "requested_limit_amount": "200",
                "valid_from": (now - timedelta(hours=1)).isoformat(),
                "valid_until": (now + timedelta(hours=2)).isoformat(),
                "reason": "SIMULATED额度政策预算申请",
                "evidence_refs": [evidence_content["content_id"]],
            }
        ),
        str(uuid4()),
    )
    assert created.latest_adjustment_ref is not None
    grant_permissions(environment, created.latest_adjustment_ref, ("budget_adjustment.read",))
    adjustment = budgets.adjustment(
        authority(created.latest_adjustment_ref, "budget_adjustment.read"),
        created.latest_adjustment_ref,
    )
    requester = environment.identity
    environment.identity = requester.model_copy(
        update={
            "subject": str(uuid4()),
            "principal": requester.principal.model_copy(update={"principal_id": uuid4()}),
            "memberships": tuple(
                item.model_copy(update={"membership_id": uuid4()}) for item in requester.memberships
            ),
            "grants": (),
        }
    )
    environment.store.put_identity(environment.identity)
    grant_permissions(environment, adjustment.adjustment_id, ("budget_adjustment.approve",))
    approved = budgets.decide_adjustment(
        authority(adjustment.adjustment_id, "budget_adjustment.approve"),
        adjustment.adjustment_id,
        BudgetApprovalInput.model_validate(
            {
                "expected_version": adjustment.version,
                "expected_scope_version": adjustment.expected_scope_version,
                "decision": "APPROVE",
                "reason": "SIMULATED独立员工批准预算",
                "evidence_refs": [evidence_content["content_id"]],
            }
        ),
        str(uuid4()),
    )
    assert approved.approved_by == environment.identity.principal.principal_id
    environment.identity = requester
    grant_permissions(environment, approved.scope_id, ("budget_scope.read",))
    definition = quota_policy(
        requester.principal.principal_id, uuid4(), uuid4(), organization, "SIMULATED-FR31"
    )
    definition["daily_budget"]["budget_scope_id"] = str(approved.scope_id)
    headers, revision, content = create_revision(
        environment,
        asset_client,
        {"kind": "ACCESS_QUOTA_POLICY", "schema_version": "1.0.0", "content": definition},
    )
    publish_revision(asset_client, headers, revision)
    grant_request = GrantRequestDefinition.model_validate(
        {
            **{
                key: definition[key]
                for key in (
                    "resource_kind",
                    "resource_id",
                    "resource_revision",
                    "consumer",
                    "scope_ref",
                    "actions",
                    "purpose",
                    "valid_from",
                    "expires_at",
                )
            },
            "budget_scope_id": str(approved.scope_id),
            "quota_policy_ref": revision["asset_revision_id"],
            "policy_ref": str(uuid4()),
            "replaces_grant_id": None,
            "reason": "SIMULATED已发布额度政策消费",
        }
    )
    target = UUID(str(definition["resource_id"]))
    grant_permissions(environment, target, ("access_grant.request",))

    def read_budget(
        connection: Connection, context: TrustedExecutionContext, budget_id: UUID
    ) -> BudgetScopeView:
        current = current_asset(connection, context, budget_id, "budget_scope.read")
        return budgets.scope_in_transaction(connection, current, budget_id)

    context = authority(target, "access_grant.request")
    with budget_engine.begin() as connection:
        scope(connection, context)
        snapshot = read_access_quota_policy_in_transaction(
            connection, assets, context, grant_request, current_asset, read_budget
        )
        assert snapshot.checksum == content["checksum"]
        assert snapshot.revision == "1"
        assert snapshot.budget == approved
        assert snapshot.definition.requests_per_minute == "120"
    with budget_engine.begin() as connection:
        scope(connection, context)
        with pytest.raises(AssetFailure) as denied:
            read_access_quota_policy_in_transaction(
                connection,
                assets,
                context,
                grant_request.model_copy(update={"resource_id": uuid4()}),
                current_asset,
                read_budget,
            )
        assert denied.value.code == "QUOTA_REQUEST_DENIED"
    record = environment.identity
    environment.identity = record.model_copy(
        update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": tuple(item for item in record.grants if item.action != "budget_scope.read"),
        }
    )
    environment.store.put_identity(environment.identity)
    context = authority(target, "access_grant.request")
    with budget_engine.begin() as connection:
        scope(connection, context)
        with pytest.raises(IdentityFailure) as revoked:
            read_access_quota_policy_in_transaction(
                connection, assets, context, grant_request, current_asset, read_budget
            )
        assert revoked.value.code == "RESOURCE_ACCESS_DENIED"


@pytest.mark.parametrize("state", ["Unknown", "NotApplicable"])
def test_published_quota_preserves_unknown_and_inapplicable_budget(
    environment: IdentityEnvironment, asset_client: TestClient, budget_engine: Engine, state: str
) -> None:
    application = cast(FastAPI, asset_client.app)
    assets = cast(AssetService, application.state.asset_service)
    organization = environment.identity.memberships[0].organization_id
    definition = quota_policy(
        environment.identity.principal.principal_id,
        uuid4(),
        uuid4(),
        organization,
        "SIMULATED-FR31",
    )
    definition["daily_budget"] = {
        "state": state,
        "limit_amount": None,
        "currency": None,
        "budget_scope_id": None,
        "timezone": None,
        "reason_ref": "SIMULATED预算状态依据-" + state,
        "evidence_refs": ["SIMULATED额度政策原依据"],
    }
    headers, revision, _ = create_revision(
        environment,
        asset_client,
        {"kind": "ACCESS_QUOTA_POLICY", "schema_version": "1.0.0", "content": definition},
    )
    publish_revision(asset_client, headers, revision)
    target = UUID(str(definition["resource_id"]))
    grant_permissions(environment, target, ("access_grant.request",))
    identity = cast(IdentityService, application.state.identity_service)
    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment.settings.environment_id,
            organization_id=organization,
            resource_id=target,
            action="access_grant.request",
            purpose="SIMULATED-FR31",
        ),
    )
    grant_request = GrantRequestDefinition.model_validate(
        {
            **{
                key: definition[key]
                for key in (
                    "resource_kind",
                    "resource_id",
                    "resource_revision",
                    "consumer",
                    "scope_ref",
                    "actions",
                    "purpose",
                    "valid_from",
                    "expires_at",
                )
            },
            "budget_scope_id": None,
            "quota_policy_ref": revision["asset_revision_id"],
            "policy_ref": str(uuid4()),
            "replaces_grant_id": None,
            "reason": "SIMULATED预算状态消费",
        }
    )

    def read_budget(
        connection: Connection, caller: TrustedExecutionContext, budget_id: UUID
    ) -> BudgetScopeView:
        raise AssertionError("当前预算状态没有预算编号，读取动作无效")

    with budget_engine.begin() as connection:
        scope(connection, context)
        if state == "Unknown":
            with pytest.raises(AssetFailure) as unknown:
                read_access_quota_policy_in_transaction(
                    connection, assets, context, grant_request, assets.authorize, read_budget
                )
            assert unknown.value.code == "QUOTA_BUDGET_UNKNOWN"
        else:
            result = read_access_quota_policy_in_transaction(
                connection, assets, context, grant_request, assets.authorize, read_budget
            )
            assert result.budget is None
            assert result.definition.daily_budget.limit_amount is None
            assert (
                result.definition.daily_budget.reason_ref
                == definition["daily_budget"]["reason_ref"]
            )
