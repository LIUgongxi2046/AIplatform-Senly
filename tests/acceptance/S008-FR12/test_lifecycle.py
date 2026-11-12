from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from senly.runtime.lifecycle import ALLOWED_TRANSITIONS, TERMINAL_STATES, RunFacts, reduce_run

NOW = datetime.now(UTC)


def facts(state: str, **values: object) -> RunFacts:
    return replace(RunFacts(state, NOW + timedelta(minutes=10), NOW), **values)


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES))
def test_terminal_state_preserves_late_facts(state: str) -> None:
    assert reduce_run(facts(state, cancelled=True, unknown_writes=1, goal_verified=True)) == state


@pytest.mark.parametrize("source,target", sorted(ALLOWED_TRANSITIONS))
def test_all_28_transitions_require_corresponding_facts(source: str, target: str) -> None:
    values = {
        "Running": {"admission_verified": True, "ready_steps": 1},
        "Rejected": {"rejected": True},
        "Cancelled": {"cancelled": True},
        "Expired": {"now": NOW + timedelta(hours=1)},
        "WaitingHuman": {"human_waits": 1},
        "WaitingDevice": {"device_waits": 1},
        "Unknown": {"unknown_writes": 1},
        "Succeeded": {"goal_verified": True},
        "Failed": {"failed_steps": 1, "source_not_executed": True, "recovery_impossible": True},
    }
    assert reduce_run(facts(source, **values[target])) == target


def test_blocker_priority_preserves_unknown_then_work_then_human() -> None:
    base = facts("Running", unknown_writes=1, ready_steps=1, human_waits=1, device_waits=1)
    assert reduce_run(base) == "Unknown"
    assert reduce_run(replace(base, unknown_writes=0)) == "Running"
    assert reduce_run(replace(base, unknown_writes=0, ready_steps=0)) == "WaitingHuman"
    assert (
        reduce_run(replace(base, unknown_writes=0, ready_steps=0, human_waits=0)) == "WaitingDevice"
    )


def test_unknown_cannot_be_interpreted_as_success_or_rejection() -> None:
    assert reduce_run(facts("Unknown", unknown_writes=1, rejected=True)) == "Unknown"
    with pytest.raises(ValueError):
        reduce_run(facts("Unknown", goal_verified=True))


def test_transition_count_and_missing_dependency_failure() -> None:
    assert len(ALLOWED_TRANSITIONS) == 28
    with pytest.raises(ValueError):
        reduce_run(facts("Running"))
