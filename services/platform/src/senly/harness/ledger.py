from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue, TypeAdapter
from sqlalchemy.engine import Connection

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.governance_upgrade_models import (
    HookDecision,
    HookDecisionRecord,
    HookMountPoint,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext

from .errors import reject
from .hooks import Facts, HookRule, decide
from .privacy import sanitize
from .store import hook_decisions, view

REPLAY_FACT_GROUPS = frozenset({"tool", "schema", "approval", "session", "budget", "unit"})
JSON = TypeAdapter(JsonValue)


class HookLedger:
    def __init__(self, audit: AuditStore) -> None:
        self.audit = audit

    def record(self, connection: Connection, context: TrustedExecutionContext,
               run_id: UUID, step_id: UUID, point: HookMountPoint, rules: Sequence[HookRule],
               facts: Facts, retention_policy_id: UUID) -> HookDecisionRecord:
        if context.resource_id != run_id or context.action != "harness.hook.evaluate":
            reject(403, "HARNESS_RUN_SCOPE_DENIED", "当前授权不能判定该运行的策略")
        verdict = decide(point, rules, facts)
        record_id, event_id, now = uuid4(), uuid4(), datetime.now(UTC)
        evidence = []
        if verdict.policy_id is not None:
            evidence.append(EvidenceRef(
                root=f"harness-policy:{verdict.policy_id}:{verdict.policy_version}",
            ))
        self.audit.append(connection, context, AuditEventDraft(
            event_id=event_id, resource_id=run_id,
            event_type="harness.hook_decided", run_id=run_id, step_id=step_id,
            trace_id=None, span_id=None, parent_span_id=None, occurred_at=now,
            object_ref=f"harness-hook-decision:{record_id}", object_version="1",
            outcome=(
                Outcome.Rejected if verdict.decision == HookDecision.Deny else
                Outcome.Accepted if verdict.decision == HookDecision.Ask else Outcome.Succeeded
            ),
            evidence_refs=evidence,
            retention_policy_id=retention_policy_id, correction_of=None,
            correction_reason=None, integrity_state=IntegrityState.Complete,
        ))
        row = connection.execute(hook_decisions.insert().values(
            environment_id=context.environment_id, organization_id=context.organization_id,
            record_id=record_id, run_id=run_id, step_id=step_id, mount_point=point.value,
            policy_id=verdict.policy_id, policy_version=verdict.policy_version,
            decision=verdict.decision.value, reason_code=verdict.reason_code,
            audit_event_id=event_id, latency_ms=(verdict.latency_ns + 999_999) // 1_000_000,
            recorded_at=now, replay_facts=sanitize(JSON.validate_python({
                key: value for key, value in facts.items() if key in REPLAY_FACT_GROUPS
            })),
        ).returning(*hook_decisions.c)).mappings().one()
        return view(HookDecisionRecord, row)
