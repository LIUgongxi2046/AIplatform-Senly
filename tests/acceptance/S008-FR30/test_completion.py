from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from senly.cases.completion import CaseIncomplete, CompletionFacts, assert_can_complete
from senly.contracts.case_models import Authority, Authority1, BusinessState
from senly.identity.models import TrustedExecutionContext


@pytest.fixture
def context() -> TrustedExecutionContext:
    principal_id = uuid4()
    return TrustedExecutionContext(
        environment_id=uuid4(),
        organization_id=uuid4(),
        resource_id=uuid4(),
        action="case.complete",
        purpose="SIMULATED-FR30",
        initiator_id=principal_id,
        executor_id=principal_id,
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=datetime.now(UTC),
    )


@pytest.fixture
def facts(context: TrustedExecutionContext) -> CompletionFacts:
    tasks = frozenset({uuid4(), uuid4()})
    return CompletionFacts(
        environment_id=context.environment_id,
        organization_id=context.organization_id,
        case_id=context.resource_id,
        status="AwaitingAcceptance",
        authority=Authority.SOURCE_SYSTEM,
        required_work_items=tasks,
        completed_work_items=tasks,
        pending_handoffs=frozenset(),
        source_business_state=BusinessState(
            authority=Authority1.SOURCE_SYSTEM,
            object_id="SIMULATED-OA-30",
            state="Accepted",
            version="4",
            evidence_refs=["SIMULATED-source-receipt-4"],
            not_applicable_reason=None,
        ),
        source_terminal=True,
        acceptance_ref=uuid4(),
        requires_constraints=False,
        constraint_version=None,
        constraints_satisfied=None,
        unresolved_result_refs=frozenset(),
    )


def test_all_required_work_and_source_and_final_acceptance_allow_completion(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
) -> None:
    assert_can_complete(context, facts)


@pytest.mark.parametrize(
    "change",
    [
        {"completed_work_items": frozenset[UUID]()},
        {"pending_handoffs": frozenset({uuid4()})},
        {"source_terminal": None},
        {"source_terminal": False},
        {"acceptance_ref": None},
        {"status": "InProgress"},
        {"unresolved_result_refs": frozenset({"SIMULATED-original-unknown"})},
        {
            "requires_constraints": True,
            "constraint_version": uuid4(),
            "constraints_satisfied": False,
        },
        {"requires_constraints": True, "constraint_version": None, "constraints_satisfied": True},
    ],
)
def test_partial_unknown_unaccepted_or_invalid_constraints_keep_case_open(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
    change: dict[str, object],
) -> None:
    with pytest.raises(CaseIncomplete):
        assert_can_complete(context, replace(facts, **change))


@pytest.mark.parametrize("field", ["environment_id", "organization_id", "case_id"])
def test_completion_rejects_another_scope(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
    field: str,
) -> None:
    with pytest.raises(PermissionError):
        assert_can_complete(context, replace(facts, **{field: uuid4()}))


def test_another_action_cannot_complete_case(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
) -> None:
    with pytest.raises(PermissionError):
        assert_can_complete(context.model_copy(update={"action": "case.read"}), facts)


@pytest.mark.parametrize("field", ["object_id", "state", "version", "evidence_refs"])
def test_source_terminal_requires_original_object_version_and_evidence(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
    field: str,
) -> None:
    value: list[str] | None = [] if field == "evidence_refs" else None
    source = facts.source_business_state.model_copy(update={field: value})
    with pytest.raises(CaseIncomplete):
        assert_can_complete(context, replace(facts, source_business_state=source))


def test_platform_case_uses_its_own_approved_completion_rule(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
) -> None:
    source = facts.source_business_state.model_copy(update={"authority": Authority1.PLATFORM_CASE})
    assert_can_complete(
        context,
        replace(
            facts,
            authority=Authority.PLATFORM_CASE,
            source_business_state=source,
            source_terminal=None,
        ),
    )


def test_current_valid_constraint_version_allows_resource_plan_completion(
    context: TrustedExecutionContext,
    facts: CompletionFacts,
) -> None:
    assert_can_complete(
        context,
        replace(
            facts, requires_constraints=True, constraint_version=uuid4(), constraints_satisfied=True
        ),
    )
