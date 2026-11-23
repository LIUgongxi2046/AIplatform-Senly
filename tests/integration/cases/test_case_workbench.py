from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr
from senly.cases.api import (
    CaseNotificationCenter,
    CaseWorkbench,
    WorkItemCompletions,
    install_case_api,
)
from senly.contracts.case_models import CaseView
from senly.governance.audit import AuditStore
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.runtime.cursors import CursorCodec

from tests.integration.cases.test_case_migration import case_database
from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment

__all__ = ["case_database", "case_read_environment"]


def finance_profile() -> dict[str, object]:
    return {
        "mode": "finance_discrepancy",
        "period": "2026年10月",
        "entity": "SIMULATED运营中心",
        "statement_ref": "BILL-202610-086",
        "statement_version": "1",
        "source_amount": "128460.00",
        "statement_amount": "128680.00",
        "difference_reason": "2 笔运费归属待核查",
        "quality_state": "Pending",
        "check_items": [
            {
                "name": "运费归属",
                "source_location": "账单第 4 页",
                "fact": "2 笔运费跨账期",
                "owner": str(uuid4()),
            }
        ],
        "disposal_items": [
            {
                "object_name": "运费凭证",
                "expected": "运输费用凭证 2 份",
                "boundary": "本账期",
                "verified": False,
            }
        ],
        "original_approval_ref": "FIN-APP-1107-028",
    }


@pytest.fixture
def workbench_environment(
    case_read_environment: CaseReadEnvironment,
) -> Iterator[CaseReadEnvironment]:
    environment = case_read_environment
    original = environment.identity.identity
    organization = original.memberships[0].organization_id
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=original.environment_id,
        organization_id=organization,
        retention_policy_id=uuid4(),
        source_ref="urn:senly:simulation:FR30:audit-retention:1",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    reader = environment.reader
    audit = AuditStore(reader.schemas)
    workbench = CaseWorkbench(reader, audit, SimulatedRetentionPolicySource((policy,)))

    def authorize(
        request: Request,
        resource_id: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated = reader.authority.authenticate(request, credentials)
        context = reader.authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=original.environment_id,
                organization_id=organization,
                resource_id=resource_id,
                action=action,
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    grants = tuple(
        original.grants[0].model_copy(
            update={"grant_id": uuid4(), "resource_id": organization, "action": action}
        )
        for action in ("case.create", "notification.read")
    )
    environment.identity.identity = original.model_copy(
        update={"grants": (*original.grants, *grants), "policy_version": "10"}
    )
    environment.identity.store.put_identity(environment.identity.identity)
    application = cast(FastAPI, environment.client.app)
    install_case_api(
        application,
        workbench,
        WorkItemCompletions(reader, audit, SimulatedRetentionPolicySource((policy,))),
        CaseNotificationCenter(
            reader,
            CursorCodec(SecretStr("x" * 48), 3600),
            audit,
            SimulatedRetentionPolicySource((policy,)),
        ),
        authorize,
        organization,
    )
    yield environment


def grant_case(environment: CaseReadEnvironment, case_id: UUID, actions: tuple[str, ...]) -> None:
    original = environment.identity.identity
    grants = tuple(
        original.grants[0].model_copy(
            update={"grant_id": uuid4(), "resource_id": case_id, "action": action}
        )
        for action in actions
    )
    environment.identity.identity = original.model_copy(
        update={"grants": (*original.grants, *grants), "policy_version": "11"}
    )
    environment.identity.store.put_identity(environment.identity.identity)


def create_case(environment: CaseReadEnvironment, profile: dict[str, object]) -> CaseView:
    principal = environment.identity.identity.principal.principal_id
    response = environment.client.post(
        "/api/v1/cases",
        json={
            "mode": profile["mode"],
            "title": "SIMULATED财务差异事项",
            "business_key": "SIMULATED-finance-" + uuid4().hex,
            "owner_id": str(principal),
            "priority": "High",
            "deadline_at": (datetime.now(UTC) + timedelta(hours=8)).isoformat(),
            "receiver_role": "财务岗位",
            "source_refs": ["urn:senly:simulation:finance:source:1"],
            "profile": profile,
        },
        headers={**environment.headers(), "Idempotency-Key": "SIMULATED-create-" + uuid4().hex},
    )
    assert response.status_code == 201, response.text
    return CaseView.model_validate(response.json())


def test_finance_case_completes_after_check_disposal_and_receipt(
    workbench_environment: CaseReadEnvironment,
) -> None:
    environment = workbench_environment
    case = create_case(environment, finance_profile())
    assert case.status == "AwaitingAssignment"
    grant_case(
        environment,
        case.case_id,
        (
            "case.read",
            "case.assign",
            "case.accept",
            "case.decide",
            "case.dispose",
            "case.receive",
            "case.complete",
        ),
    )
    workbench = environment.client.get(
        f"/api/v1/cases/{case.case_id}/workbench", headers=environment.headers()
    )
    assert workbench.status_code == 200, workbench.text
    document = workbench.json()
    assert document["mode"] == "finance_discrepancy"
    assert document["profile"]["difference_amount"] == "220.00"
    assert document["timeline"][0]["title"] == "新建事项"

    principal = environment.identity.identity.principal.principal_id
    assigned = environment.client.post(
        f"/api/v1/cases/{case.case_id}/assign",
        json={
            "receiver_id": str(principal),
            "receiver_role": "财务岗位",
            "deadline_at": (datetime.now(UTC) + timedelta(hours=8)).isoformat(),
            "reason": "SIMULATED分配财务岗位",
        },
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-assign",
            "If-Match": '"1"',
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "AwaitingReceipt"

    accepted = environment.client.post(
        f"/api/v1/cases/{case.case_id}/accept",
        json={"reason": "SIMULATED本人接收", "result_refs": []},
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-accept",
            "If-Match": '"2"',
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "InProgress"

    decision = environment.client.post(
        f"/api/v1/cases/{case.case_id}/decisions",
        json={
            "decision": "confirm",
            "reason": "SIMULATED财务核查通过",
            "verified": True,
            "quality_state": "Passed",
        },
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-decision",
            "If-Match": '"3"',
        },
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "InProgress"

    disposal_body = {
        "explanation": "运费跨账期入账",
        "evidence_refs": ["urn:senly:simulation:finance:evidence:1"],
        "approval_ref": str(uuid4()),
        "items": [
            {
                "object_name": "运费凭证",
                "expected": "运输费用凭证 2 份",
                "boundary": "本账期",
                "verified": True,
            }
        ],
        "reason": "SIMULATED处置确认",
    }
    disposal = environment.client.post(
        f"/api/v1/cases/{case.case_id}/disposal",
        json=disposal_body,
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-disposal",
            "If-Match": '"4"',
        },
    )
    assert disposal.status_code == 200, disposal.text
    assert disposal.json()["status"] == "AwaitingAcceptance"
    repeated = environment.client.post(
        f"/api/v1/cases/{case.case_id}/disposal",
        json=disposal_body,
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-disposal",
            "If-Match": '"4"',
        },
    )
    assert repeated.status_code == 200 and repeated.json() == disposal.json()

    receipt = environment.client.post(
        f"/api/v1/cases/{case.case_id}/receipts",
        json={
            "reason": "SIMULATED财务结果已接收",
            "result_refs": ["urn:senly:simulation:finance:receipt:1"],
        },
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-receipt",
            "If-Match": '"5"',
        },
    )
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["status"] == "AwaitingAcceptance"

    completed = environment.client.post(
        f"/api/v1/cases/{case.case_id}/complete",
        json={
            "reason": "SIMULATED财务事项完成",
            "result_refs": ["urn:senly:simulation:finance:complete:1"],
        },
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-complete",
            "If-Match": '"6"',
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "Completed"


def test_workbench_scope_and_notification_records(
    workbench_environment: CaseReadEnvironment,
) -> None:
    environment = workbench_environment
    case = create_case(environment, finance_profile())
    grant_case(environment, case.case_id, ("case.read",))
    notifications = environment.client.get(
        "/api/v1/case-notifications?limit=20", headers=environment.headers()
    )
    assert notifications.status_code == 200, notifications.text
    page = notifications.json()
    assert page["items"]
    assert page["items"][0]["case_id"] == str(case.case_id)
    assert page["items"][0]["status"] == "Pending"
    detail = environment.client.get(
        f"/api/v1/case-notifications/{page['items'][0]['notification_id']}",
        headers=environment.headers(),
    )
    assert detail.status_code == 200, detail.text
    wrong_scope = environment.client.get(
        f"/api/v1/cases/{uuid4()}/workbench", headers=environment.headers()
    )
    assert wrong_scope.status_code == 403
    assert page["items"][0]["version"] == "1"
