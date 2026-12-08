from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue
from senly.contracts.governance_upgrade_models import (
    HarnessProfilePatchInput,
    HarnessProfileRevision,
    HarnessProfileStatus,
    HookDecision,
    HookMountPoint,
    Scope,
)
from senly.identity.errors import IdentityFailure


def test_enterprise_denial_wins_without_mutating_tool_parameters():
    from senly.harness.hooks import HookRule, decide

    rules = [
        HookRule(uuid4(), 1, HookMountPoint.PreToolUse, 1, Scope.APP_TEMPLATE,
                 HookDecision.Allow, {"op": "cmp", "field": "tool.mutating",
                                      "comparator": "eq", "value": True}),
        HookRule(uuid4(), 7, HookMountPoint.PreToolUse, 900, Scope.ENTERPRISE_MANDATORY,
                 HookDecision.Deny, {"op": "cmp", "field": "approval.valid",
                                     "comparator": "ne", "value": True}),
    ]
    facts = {"tool": {"mutating": True}, "approval": {"valid": False},
             "params": {"quantity": 3}}
    original = deepcopy(facts)
    result = decide(HookMountPoint.PreToolUse, rules, facts)
    assert result.decision == HookDecision.Deny
    assert result.policy_id == rules[1].policy_id
    assert result.policy_version == 7
    assert facts == original


@pytest.mark.parametrize("field", ["unknown.valid", "approval.__class__", "schema.valid(output)"])
def test_hook_field_is_a_data_path(field: str):
    from senly.harness.hooks import compile_ast

    with pytest.raises(IdentityFailure) as failure:
        compile_ast({"op": "cmp", "field": field, "comparator": "eq", "value": True})
    assert failure.value.code == "HOOK_AST_INVALID"


def test_hook_depth_is_bounded():
    from senly.harness.hooks import compile_ast

    predicate = {"op": "cmp", "field": "schema.valid", "comparator": "eq", "value": True}
    for _ in range(6):
        predicate = {"op": "not", "child": predicate}
    with pytest.raises(IdentityFailure) as failure:
        compile_ast(predicate)
    assert failure.value.status_code == 422


def test_harness_patch_requires_a_non_null_change_and_canary_only_allows_traffic():
    from senly.harness.profiles import profile_patch

    assert profile_patch(HarnessProfileStatus.Canary, HarnessProfilePatchInput(
        expected_version="4", canary_pct=10,
    )) == {"canary_pct": 10}
    for payload in ({}, {"canary_pct": None}, {"canary_pct": 10, "max_turns": 6}):
        with pytest.raises(IdentityFailure):
            profile_patch(HarnessProfileStatus.Canary, HarnessProfilePatchInput.model_validate(
                {"expected_version": "4", **payload},
            ))


def test_trajectory_removes_sensitive_fields_and_redacts_contact_text():
    from senly.harness.privacy import sanitize

    source: JsonValue = {"authorization": "test-only", "context": {"employee_account": "a1234"},
                         "summary": "联系 13800138000 或 lab@example.test 核对门店"}
    result = sanitize(source)
    assert result == {"context": {}, "summary": "联系 [REDACTED] 或 [REDACTED] 核对门店"}


def test_eligible_canary_sets_six_turn_limit_and_active_is_required() -> None:
    from senly.harness.profiles import RunLimits, select_revision

    now = datetime.now(UTC)
    active = HarnessProfileRevision.model_validate({
        "profile_id": uuid4(), "environment_id": uuid4(), "organization_id": uuid4(),
        "code": "inventory", "name": "库存异常处置", "revision": "1", "version": "2",
        "status": "Active", "offline_gate_status": "Passed", "canary_pct": 0,
        "max_turns": 12, "max_wall_sec": 300, "max_tool_calls": 30,
        "no_progress_limit": 3, "context_token_budget": 1200, "sandbox_profile_id": uuid4(),
        "hook_policy_ids": [], "bound_application_count": 1,
        "created_by": uuid4(), "created_at": now, "updated_at": now,
    })
    canary = HarnessProfileRevision.model_validate(active.model_dump() | {
        "profile_id": uuid4(), "revision": "2", "version": "3", "status": "Canary",
        "canary_pct": 10, "max_turns": 6,
    })
    assert [select_revision(UUID(int=i), active, canary) for i in range(100)].count(canary) == 10
    open_run_profile = select_revision(UUID(int=5), active, canary)
    assert select_revision(UUID(int=5), active, None) == active
    limits = RunLimits(6, 0, 0, 1000, now)
    limits.check(active, now)
    with pytest.raises(IdentityFailure) as stopped:
        limits.check(open_run_profile, now)
    assert stopped.value.code == "HARNESS_TURN_LIMIT"
    with pytest.raises(IdentityFailure) as missing:
        select_revision(uuid4(), None, None)
    assert missing.value.status_code == 422


def test_sandbox_uses_a_scoped_workspace_and_verifies_cleanup(tmp_path: Path):
    from senly.harness.isolation import SimulatedIsolation

    adapter = SimulatedIsolation(tmp_path)
    receipt = adapter.execute(uuid4(), 10, b"inventory-receipt")
    assert receipt.exit_code == 0
    assert receipt.cleaned is True
    assert not list(tmp_path.iterdir())
