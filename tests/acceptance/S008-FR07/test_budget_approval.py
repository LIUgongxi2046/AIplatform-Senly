from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.metering_models import (
    BudgetAdjustmentInput,
    BudgetApprovalInput,
    BudgetScopeInput,
    BudgetScopeView,
)
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.approval import BudgetApprovalService
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from test_model_api import grant

from tests.security.test_request_identity import IdentityEnvironment


def test_budget_creation_rechecks_current_identity_and_is_idempotent(
    environment: IdentityEnvironment, gateway_engine: Engine, engine: Engine
) -> None:
    organization = environment.identity.memberships[0].organization_id
    grant(environment, organization, "budget_scope.create")
    app = cast(FastAPI, environment.client().app)
    identity = cast(IdentityService, app.state.identity_service)
    store = cast(PostgresIdentityStore, environment.store)
    authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment.settings.environment_id,
            organization_id=organization,
            resource_id=organization,
            action="budget_scope.create",
            purpose="SIMULATED-FR07",
        ),
    )
    authenticated_by_principal = {context.executor_id: authenticated}

    def authorize(
        connection: Connection, current: TrustedExecutionContext, resource: UUID, action: str
    ) -> None:
        require_current_authorization(
            connection,
            store,
            identity,
            current,
            resource,
            action,
            restricted_locks=True,
            authenticated_identity=authenticated_by_principal[current.executor_id],
        )

    service = BudgetApprovalService(gateway_engine, authorize)
    now = datetime.now(UTC)
    request = BudgetScopeInput.model_validate(
        {
            "parent_scope_id": None,
            "scope_kind": "EMPLOYEE",
            "subject_ref": str(context.initiator_id),
            "currency": "CNY",
            "requested_limit_amount": "20",
            "valid_from": (now - timedelta(minutes=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "reason": "SIMULATED预算申请",
            "evidence_refs": [str(uuid4())],
        }
    )

    def submit(_: int) -> BudgetScopeView:
        return service.create(context, request, "SIMULATED-budget")

    with ThreadPoolExecutor(max_workers=2) as pool:
        views = list(pool.map(submit, range(2)))
    assert views[0] == views[1]
    assert views[0].state.value == "Draft" and views[0].limit_amount is None
    child = request.model_copy(update={"parent_scope_id": views[0].scope_id})
    with pytest.raises(PermissionError, match="父预算"):
        service.create(context, child, "SIMULATED-child")
    changed = request.model_copy(update={"requested_limit_amount": "21"})
    with pytest.raises(ValueError, match="幂等键"):
        service.create(context, changed, "SIMULATED-budget")
    grant(environment, views[0].scope_id, "budget_scope.request")
    adjustment_context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=views[0].scope_id,
            action="budget_scope.request",
            purpose=context.purpose,
        ),
    )
    adjustment_input = BudgetAdjustmentInput.model_validate(
        {
            "expected_version": views[0].version,
            "requested_limit_amount": "25",
            "valid_from": request.valid_from,
            "valid_until": request.valid_until,
            "reason": "SIMULATED预算调整",
            "evidence_refs": [str(uuid4())],
        }
    )
    adjustment = service.request_adjustment(
        adjustment_context, views[0].scope_id, adjustment_input, "SIMULATED-adjustment"
    )
    assert adjustment.state.value == "Pending" and adjustment.expected_scope_version == "2"
    assert (
        service.request_adjustment(
            adjustment_context, views[0].scope_id, adjustment_input, "SIMULATED-adjustment"
        )
        == adjustment
    )
    with pytest.raises(ValueError, match="版本"):
        service.request_adjustment(
            adjustment_context, views[0].scope_id, adjustment_input, "SIMULATED-stale-adjustment"
        )
    grant(environment, adjustment.adjustment_id, "budget_adjustment.approve")
    self_context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=adjustment.adjustment_id,
            action="budget_adjustment.approve",
            purpose=context.purpose,
        ),
    )
    decision = BudgetApprovalInput.model_validate(
        {
            "expected_version": adjustment.version,
            "expected_scope_version": adjustment.expected_scope_version,
            "decision": "APPROVE",
            "reason": "SIMULATED预算审批",
            "evidence_refs": [str(uuid4())],
        }
    )
    with pytest.raises(PermissionError, match="本人"):
        service.decide_adjustment(self_context, adjustment.adjustment_id, decision, "self-review")
    original_identity = environment.identity
    environment.identity = original_identity.model_copy(
        update={
            "subject": str(uuid4()),
            "principal": original_identity.principal.model_copy(update={"principal_id": uuid4()}),
            "grants": (),
        }
    )
    environment.store.put_identity(environment.identity)
    grant(environment, adjustment.adjustment_id, "budget_adjustment.approve")
    reviewer_authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    reviewer_context = identity.authorize(
        reviewer_authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=adjustment.adjustment_id,
            action="budget_adjustment.approve",
            purpose=context.purpose,
        ),
    )
    reviewer_identity = environment.identity
    authenticated_by_principal[reviewer_context.executor_id] = reviewer_authenticated

    def approve(_: int) -> BudgetScopeView:
        return service.decide_adjustment(
            reviewer_context, adjustment.adjustment_id, decision, "SIMULATED-approve"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        approvals = list(pool.map(approve, range(2)))
    assert approvals[0] == approvals[1]
    approved = approvals[0]
    assert approved.state.value == "Active" and approved.limit_amount == "25.00000000"
    assert (
        service.decide_adjustment(
            reviewer_context, adjustment.adjustment_id, decision, "SIMULATED-approve"
        )
        == approved
    )
    with pytest.raises(ValueError, match="版本"):
        service.decide_adjustment(
            reviewer_context, adjustment.adjustment_id, decision, "SIMULATED-stale-approve"
        )
    environment.identity = original_identity
    adjustment_context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=views[0].scope_id,
            action="budget_scope.request",
            purpose=context.purpose,
        ),
    )
    rejected_request = adjustment_input.model_copy(update={"expected_version": approved.version})
    rejected_adjustment = service.request_adjustment(
        adjustment_context, views[0].scope_id, rejected_request, "SIMULATED-second-adjustment"
    )
    environment.identity = reviewer_identity
    grant(environment, rejected_adjustment.adjustment_id, "budget_adjustment.approve")
    reviewer_authenticated = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    reviewer_context = identity.authorize(
        reviewer_authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=rejected_adjustment.adjustment_id,
            action="budget_adjustment.approve",
            purpose=context.purpose,
        ),
    )
    authenticated_by_principal[reviewer_context.executor_id] = reviewer_authenticated
    rejection = BudgetApprovalInput.model_validate(
        {
            "expected_version": rejected_adjustment.version,
            "expected_scope_version": rejected_adjustment.expected_scope_version,
            "decision": "REJECT",
            "reason": "SIMULATED拒绝",
            "evidence_refs": [str(uuid4())],
        }
    )
    rejected = service.decide_adjustment(
        reviewer_context, rejected_adjustment.adjustment_id, rejection, "SIMULATED-reject"
    )
    assert rejected.state.value == "Active" and rejected.limit_amount == approved.limit_amount
    environment.identity = original_identity
    grant(environment, approved.scope_id, "budget_scope.read")
    read_context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=approved.scope_id,
            action="budget_scope.read",
            purpose=context.purpose,
        ),
    )
    with gateway_engine.begin() as connection:
        observed = service.scope_in_transaction(connection, read_context, approved.scope_id)
    assert observed == service.scope(read_context, approved.scope_id)
    assert observed.state.value == "Active" and observed.limit_amount == "25.00000000"
    tooling_engine = create_engine(gateway_engine.url.set(username="senly_tooling"))
    tooling_service = BudgetApprovalService(tooling_engine, authorize)
    with tooling_engine.connect() as connection:
        with pytest.raises(ValueError, match="当前事务"):
            tooling_service.scope_in_transaction(connection, read_context, approved.scope_id)
    with tooling_engine.begin() as connection:
        assert connection.scalar(text("SELECT current_user")) == "senly_tooling"
        assert (
            tooling_service.scope_in_transaction(connection, read_context, approved.scope_id)
            == observed
        )
        with pytest.raises(DBAPIError, match="lock timeout"), engine.begin() as writer:
            writer.execute(text("SET LOCAL lock_timeout='100ms'"))
            writer.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {"environment": str(context.environment_id), "organization": str(organization)},
            )
            writer.execute(
                text(
                    "UPDATE metering.budget_scope SET limit_amount=limit_amount "
                    "WHERE scope_id=:scope"
                ),
                {"scope": approved.scope_id},
            )
    with (
        pytest.raises(DBAPIError, match="Immutable budget identity"),
        tooling_engine.begin() as connection,
    ):
        tooling_service.scope_in_transaction(connection, read_context, approved.scope_id)
        connection.execute(
            text("UPDATE metering.budget_scope SET scope_id=:changed WHERE scope_id=:scope"),
            {"changed": uuid4(), "scope": approved.scope_id},
        )
    tooling_engine.dispose()
    environment.identity = environment.identity.model_copy(
        update={
            "grants": tuple(
                item for item in environment.identity.grants if item.action != "budget_scope.read"
            ),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    with gateway_engine.begin() as connection:
        with pytest.raises(IdentityFailure):
            service.scope_in_transaction(connection, read_context, approved.scope_id)
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=organization,
            resource_id=organization,
            action="budget_scope.create",
            purpose=context.purpose,
        ),
    )
    environment.identity = environment.identity.model_copy(
        update={
            "grants": tuple(
                item for item in environment.identity.grants if item.action != "budget_scope.create"
            ),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    with pytest.raises(IdentityFailure):
        service.create(context, request, "SIMULATED-budget")
