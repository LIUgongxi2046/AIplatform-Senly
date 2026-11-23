from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from senly.assets.revisions import KIND_SCHEMAS

from tests.engineering.test_model_verification_assets import capability_registry


def quota_policy(
    owner_id: UUID, resource_id: UUID, consumer_id: UUID, scope_id: UUID, purpose: str
) -> dict[str, Any]:
    current = datetime.now(UTC)
    return {
        "kind": "ACCESS_QUOTA_POLICY",
        "name": "SIMULATED接口额度政策",
        "owner_id": str(owner_id),
        "resource_kind": "API",
        "resource_id": str(resource_id),
        "resource_revision": "1",
        "consumer": {"kind": "SERVICE", "consumer_id": str(consumer_id)},
        "scope_ref": str(scope_id),
        "actions": ["api.invoke"],
        "purpose": purpose,
        "requests_per_minute": "120",
        "valid_from": (current - timedelta(minutes=1)).isoformat(),
        "expires_at": (current + timedelta(hours=1)).isoformat(),
        "daily_budget": {
            "state": "Known",
            "limit_amount": "100.00",
            "currency": "CNY",
            "budget_scope_id": str(uuid4()),
            "timezone": "Asia/Shanghai",
            "reason_ref": None,
            "evidence_refs": ["SIMULATED-approved-budget-source"],
        },
    }


def test_access_quota_policy_preserves_budget_state_and_exact_scope() -> None:
    registry = capability_registry()
    definition = quota_policy(uuid4(), uuid4(), uuid4(), uuid4(), "SIMULATED接口调用")
    registry.validate("AccessQuotaPolicyDefinition", definition)
    assert KIND_SCHEMAS["ACCESS_QUOTA_POLICY"].endswith("/$defs/AccessQuotaPolicyDefinition")
    changed = deepcopy(definition)
    changed["daily_budget"]["limit_amount"] = None
    with pytest.raises(ValueError):
        registry.validate("AccessQuotaPolicyDefinition", changed)
    for state in ("Unknown", "NotApplicable"):
        changed = deepcopy(definition)
        changed["daily_budget"] = {
            "state": state,
            "limit_amount": None,
            "currency": None,
            "budget_scope_id": None,
            "timezone": None,
            "reason_ref": "SIMULATED-budget-source-" + state,
            "evidence_refs": ["SIMULATED-budget-state-evidence"],
        }
        registry.validate("AccessQuotaPolicyDefinition", changed)
        changed["daily_budget"]["limit_amount"] = "0"
        with pytest.raises(ValueError):
            registry.validate("AccessQuotaPolicyDefinition", changed)
    changed = deepcopy(definition)
    changed["requests_per_minute"] = "0"
    with pytest.raises(ValueError):
        registry.validate("AccessQuotaPolicyDefinition", changed)
