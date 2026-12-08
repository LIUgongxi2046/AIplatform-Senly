from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid5

from pydantic import JsonValue
from sqlalchemy.engine import Connection

from senly.contracts.governance_upgrade_models import (
    FinalStatus,
    HarnessProfileRevision,
    TrajectorySnapshot,
    TrajectoryStepObservation,
)
from senly.contracts.signing import parameter_digest
from senly.runtime.results import RunScope, set_scope

from .errors import reject
from .privacy import sanitize
from .store import trajectories, view


def store_terminal_snapshot(
    connection: Connection, scope: RunScope, profile: HarnessProfileRevision,
    final_status: FinalStatus, tokens: int, observations: Sequence[TrajectoryStepObservation],
) -> TrajectorySnapshot:
    if (profile.environment_id, profile.organization_id) != (
        scope.environment_id, scope.organization_id,
    ):
        reject(403, "HARNESS_PROFILE_SCOPE_DENIED", "修订与原运行范围不一致")
    safe_steps = [item.model_copy(update={
        "summary": sanitize(item.summary), "node_name": sanitize(item.node_name),
    }) for item in observations]
    if [item.step_index for item in safe_steps] != list(range(1, len(safe_steps) + 1)):
        reject(422, "TRAJECTORY_STEP_ORDER", "轨迹需要连续的历史步骤")
    snapshot_id = uuid5(scope.run_id, "harness-trajectory/v1")
    document: dict[str, JsonValue] = {
        "run_id": str(scope.run_id), "profile_id": str(profile.profile_id),
        "profile_revision": profile.revision, "final_status": final_status.value,
        "total_tokens": tokens, "steps": [step.model_dump(mode="json") for step in safe_steps],
    }
    digest = parameter_digest(document)
    snapshot = TrajectorySnapshot(
        **scope.parameters(), snapshot_id=snapshot_id, profile_id=profile.profile_id,
        profile_revision=profile.revision, final_status=final_status, total_tokens=tokens,
        snapshot_checksum=digest, steps=safe_steps, recorded_at=datetime.now(UTC),
    )
    set_scope(connection, scope)
    row = connection.execute(trajectories.insert().values(
        **scope.parameters(), snapshot_id=snapshot_id, profile_id=profile.profile_id,
        profile_revision=profile.revision, final_status=final_status.value, total_tokens=tokens,
        snapshot_checksum=digest, steps_summary=document["steps"],
        recorded_at=snapshot.recorded_at,
    ).returning(*trajectories.c)).mappings().one()
    return view(TrajectorySnapshot, row)
