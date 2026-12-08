from collections import Counter, defaultdict
from datetime import UTC, datetime
from uuid import UUID, uuid5

from sqlalchemy import or_, select

from senly.contracts.governance_upgrade_models import (
    DiffKind,
    HarnessProfileRevision,
    HookDecision,
    HookMountPoint,
    HookPolicyDefinition,
    StepDiff,
    TrajectoryReplayDiff,
    TrajectoryReplayRequest,
    TrajectorySnapshot,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext

from .errors import reject
from .hooks import decide
from .runtime import ProfilePin
from .store import (
    HarnessStore,
    hook_decisions,
    hooks,
    profiles,
    scope_filter,
    scoped_transaction,
    trajectories,
    view,
)


def replay_profile(
    store: HarnessStore, context: TrustedExecutionContext, snapshot_id: UUID,
    request: TrajectoryReplayRequest,
) -> TrajectoryReplayDiff:
    if request.snapshot_id != snapshot_id or not request.fix_tool_observations:
        reject(422, "TRAJECTORY_FIXED_OBSERVATIONS_REQUIRED", "回放需要固定的原轨迹观察结果")
    with scoped_transaction(store.engine, context) as connection:
        row = connection.execute(select(trajectories).where(
            scope_filter(trajectories, context), trajectories.c.snapshot_id == snapshot_id,
        )).mappings().one_or_none()
        if row is None:
            reject(404, "TRAJECTORY_UNAVAILABLE", "当前范围没有对应轨迹")
        snapshot = view(TrajectorySnapshot, row)
        target = connection.execute(select(profiles).where(
            scope_filter(profiles, context), profiles.c.profile_id == request.target_profile_id,
        )).mappings().one_or_none()
        if target is None:
            reject(404, "HARNESS_RESOURCE_UNAVAILABLE", "当前范围没有目标修订")
        policy_documents = target["fixed_hook_policies"]
        if target["status"] == "Draft":
            policy_documents = [
                view(HookPolicyDefinition, policy).model_dump(mode="json")
                for policy in connection.execute(select(hooks).where(
                    scope_filter(hooks, context), hooks.c.enabled.is_(True),
                    or_(hooks.c.scope == "ENTERPRISE_MANDATORY",
                        hooks.c.policy_id.in_(target["hook_policy_ids"])),
                ).order_by(hooks.c.policy_id)).mappings()
            ]
        profile = ProfilePin(
            profile=view(HarnessProfileRevision, target),
            policies=tuple(HookPolicyDefinition.model_validate(item)
                           for item in policy_documents),
        )
        rules = profile.rules()
        by_step = defaultdict(list)
        for item in connection.execute(select(hook_decisions).where(
            scope_filter(hook_decisions, context), hook_decisions.c.run_id == snapshot.run_id,
        ).order_by(hook_decisions.c.recorded_at, hook_decisions.c.record_id)).mappings():
            by_step[item["step_id"]].append(item)

    observation_counts = Counter(step.step_id for step in snapshot.steps)
    next_observation = Counter[UUID]()
    differences = []
    for step in snapshot.steps:
        source = by_step[step.step_id]
        if observation_counts[step.step_id] > 1:
            index = next_observation[step.step_id]
            next_observation[step.step_id] += 1
            if len(source) == observation_counts[step.step_id]:
                source = source[index:index + 1]
            else:
                source = []
        if not source or any(row["replay_facts"] is None for row in source):
            differences.append(StepDiff(
                step_index=step.step_index, diff_kind=DiffKind.BLOCKED,
                base_summary=step.summary, replay_summary="当前步骤没有完整的固定 Hook 观察资料",
            ))
            continue
        results = [
            decide(HookMountPoint(row["mount_point"]), rules, row["replay_facts"])
            for row in source
        ]
        equal = all(old["decision"] == new.decision.value
                    for old, new in zip(source, results, strict=True))
        denied = any(item.decision is HookDecision.Deny for item in results)
        kind = DiffKind.BLOCKED if denied else DiffKind.MATCHED if equal else DiffKind.CHANGED
        differences.append(StepDiff(
            step_index=step.step_index, diff_kind=kind,
            base_summary=step.summary,
            replay_summary=" · ".join(
                f'{row["mount_point"]} {result.decision.value}'
                for row, result in zip(source, results, strict=True)
            )[:2000],
        ))

    return TrajectoryReplayDiff(
        replay_id=uuid5(snapshot_id, parameter_digest(profile.model_dump(mode="json"))),
        snapshot_id=snapshot_id, base_profile_id=snapshot.profile_id,
        target_profile_id=profile.profile.profile_id, external_write_count=0,
        token_delta=0, step_diffs=differences, completed_at=datetime.now(UTC),
    )
