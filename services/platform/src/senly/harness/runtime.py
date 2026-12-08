from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.contracts.governance_upgrade_models import (
    FinalStatus,
    HarnessProfileRevision,
    HookDecision,
    HookDecisionRecord,
    HookMountPoint,
    HookPolicyDefinition,
    TrajectoryStepObservation,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import HOOK_AUDIT_SCHEMA, RunScope
from senly.runtime.stream import StreamStore

from .evaluation import enqueue_online_evaluations
from .hooks import Facts, HookRule
from .ledger import HookLedger
from .profiles import select_revision
from .releases import bindings
from .store import profiles, scope_filter, view
from .trajectory import store_terminal_snapshot


class ProfilePin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: HarnessProfileRevision
    policies: tuple[HookPolicyDefinition, ...]

    def rules(self) -> tuple[HookRule, ...]:
        return tuple(
            HookRule(policy.policy_id, int(policy.version), policy.mount_point, policy.priority,
                     policy.scope, policy.decision, policy.ast.model_dump(mode="json"))
            for policy in self.policies
        )


class RuntimeHarness:
    def __init__(self, stream: StreamStore, ledger: HookLedger, retention_policy_id: UUID) -> None:
        self.stream = stream
        self.ledger = ledger
        self.retention_policy_id = retention_policy_id
        stream.results.registry.require_schema_references((HOOK_AUDIT_SCHEMA,))
        stream.results.schema_versions[HOOK_AUDIT_SCHEMA] = "1.0.0"

    def pin(
        self, connection: Connection, context: TrustedExecutionContext,
        application_id: UUID, run_id: UUID,
    ) -> ProfilePin | None:
        binding = connection.execute(select(bindings).where(
            scope_filter(bindings, context), bindings.c.application_id == application_id,
        )).mappings().one_or_none()
        if binding is None:
            return None
        active_id, canary_id = binding["active_profile_id"], binding["canary_profile_id"]
        rows = {
            row["profile_id"]: row for row in connection.execute(select(profiles).where(
                scope_filter(profiles, context),
                profiles.c.profile_id.in_([key for key in (active_id, canary_id) if key]),
            )).mappings()
        }
        selected = select_revision(
            run_id, view(HarnessProfileRevision, rows[active_id]),
            view(HarnessProfileRevision, rows[canary_id]) if canary_id is not None else None,
        )
        return ProfilePin(
            profile=selected, policies=tuple(
                HookPolicyDefinition.model_validate(policy)
                for policy in rows[selected.profile_id]["fixed_hook_policies"]
            ),
        )

    def record(
        self, connection: Connection, scope: RunScope, context: TrustedExecutionContext,
        pin: ProfilePin, step_id: UUID, point: HookMountPoint, facts: Facts,
    ) -> HookDecisionRecord:
        authority = context.model_copy(update={
            "resource_id": scope.run_id, "action": "harness.hook.evaluate",
        })
        decision = self.ledger.record(
            connection, authority, scope.run_id, step_id, point, pin.rules(),
            facts, self.retention_policy_id,
        )
        self.stream.results.save(
            connection, scope, result_ref=decision.record_id, resource_type="audit",
            object_id=decision.record_id, version=1,
            schema_id=HOOK_AUDIT_SCHEMA, schema_version="1.0.0",
            content=decision.model_dump(mode="json"),
        )
        self.stream.publish(connection, scope, "audit.updated", result_ref=decision.record_id)
        return decision

    def terminal(
        self, connection: Connection, scope: RunScope, run: dict[str, Any], target: str,
    ) -> None:
        pinned = run["admission"].get("harness_profile")
        if pinned is None:
            return
        pin = ProfilePin.model_validate(pinned)
        rows = connection.execute(text("""
            SELECT s.step_id,s.node_key,s.status,r.content,d.mount_point,d.decision
            FROM runtime.step s
            LEFT JOIN runtime.result r USING(environment_id,organization_id,run_id,result_ref)
            LEFT JOIN harness.hook_decision_record d
                USING(environment_id,organization_id,run_id,step_id)
            WHERE (s.environment_id,s.organization_id,s.run_id) =
                (:environment_id,:organization_id,:run_id)
            ORDER BY s.activation_no,s.node_key,s.step_id,d.recorded_at,d.record_id
        """), scope.parameters()).mappings().all()
        observations = [
            TrajectoryStepObservation(
                step_index=index, step_id=row["step_id"], node_name=row["node_key"],
                mount_point=row["mount_point"],
                hook_decision=row["decision"] or HookDecision.Allow,
                observation_digest=parameter_digest(row["content"]) if
                row["content"] is not None else parameter_digest({
                    "step_id": str(row["step_id"]), "status": row["status"],
                }),
                summary=f'{row["node_key"]}: {row["status"]}',
            )
            for index, row in enumerate(rows, 1)
        ]
        known_tokens = connection.execute(text("""
            SELECT COALESCE(SUM(COALESCE(input_units,0)+COALESCE(output_units,0)),0)::integer
            FROM metering.model_call
            WHERE (environment_id,organization_id,run_id) =
                (:environment_id,:organization_id,:run_id) AND native_unit='token'
        """), scope.parameters()).scalar_one()
        snapshot = store_terminal_snapshot(
            connection, scope, pin.profile, FinalStatus(target), known_tokens, observations,
        )
        enqueue_online_evaluations(connection, scope, snapshot, run["application_id"])
