from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from senly.contracts.governance_upgrade_models import (
    HarnessProfilePatchInput,
    HarnessProfileRevision,
    HarnessProfileStatus,
    OfflineGateStatus,
)

from .errors import reject


def profile_patch(
    status: HarnessProfileStatus, body: HarnessProfilePatchInput,
) -> dict[str, object]:
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if not changes or None in changes.values():
        reject(422, "PROFILE_PATCH_EMPTY", "至少提供一个非空配置字段")
    if status is HarnessProfileStatus.Canary:
        if changes.keys() != {"canary_pct"}:
            reject(409, "IMMUTABLE_REVISION", "灰度修订仅允许调整流量比例")
    elif status is not HarnessProfileStatus.Draft:
        reject(409, "IMMUTABLE_REVISION", "当前修订仅可读取或克隆")
    return changes


def select_revision(run_id: UUID, active: HarnessProfileRevision | None,
                    canary: HarnessProfileRevision | None) -> HarnessProfileRevision:
    if (active is None or active.status != HarnessProfileStatus.Active
            or active.offline_gate_status != OfflineGateStatus.Passed):
        reject(422, "HARNESS_ACTIVE_REQUIRED", "应用需要门禁通过的生效修订")
    if canary is None:
        return active
    if ((canary.environment_id, canary.organization_id, canary.code)
        != (active.environment_id, active.organization_id, active.code)
        or canary.status != HarnessProfileStatus.Canary
        or canary.offline_gate_status != OfflineGateStatus.Passed):
        reject(422, "HARNESS_CANARY_INVALID", "灰度修订的范围或离线门禁无效")
    return canary if run_id.int % 100 < canary.canary_pct else active


@dataclass(frozen=True)
class RunLimits:
    turns: int
    tool_calls: int
    no_progress_turns: int
    context_tokens: int
    started_at: datetime

    def check(self, profile: HarnessProfileRevision, now: datetime) -> None:
        measures = (
            (self.turns >= profile.max_turns, "HARNESS_TURN_LIMIT", "执行轮次已达上限"),
            (self.tool_calls >= profile.max_tool_calls, "HARNESS_TOOL_LIMIT", "工具次数已达上限"),
            (self.no_progress_turns >= profile.no_progress_limit,
             "HARNESS_NO_PROGRESS", "无进展轮次已达上限"),
            (self.context_tokens > profile.context_token_budget,
             "HARNESS_CONTEXT_LIMIT", "上下文用量超过上限"),
            (now >= self.started_at + timedelta(seconds=profile.max_wall_sec),
             "HARNESS_WALL_LIMIT", "任务执行期限已结束"),
        )
        for exceeded, code, message in measures:
            if exceeded:
                reject(409, code, message)
