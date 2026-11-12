from dataclasses import dataclass
from datetime import datetime

TERMINAL_STATES = frozenset({"Succeeded", "Failed", "Rejected", "Expired", "Cancelled"})
ALLOWED_TRANSITIONS = frozenset(
    {
        ("Created", "Running"),
        ("Created", "Rejected"),
        ("Created", "Cancelled"),
        ("Running", "WaitingHuman"),
        ("WaitingHuman", "Running"),
        ("WaitingHuman", "Expired"),
        ("WaitingHuman", "Rejected"),
        ("WaitingHuman", "Cancelled"),
        ("Running", "WaitingDevice"),
        ("WaitingDevice", "Running"),
        ("WaitingDevice", "Expired"),
        ("WaitingDevice", "Cancelled"),
        ("WaitingDevice", "Rejected"),
        ("Running", "Unknown"),
        ("Unknown", "Running"),
        ("Unknown", "Failed"),
        ("Unknown", "Cancelled"),
        ("Running", "Succeeded"),
        ("Running", "Failed"),
        ("Running", "Rejected"),
        ("Running", "Expired"),
        ("Running", "Cancelled"),
        ("Created", "Expired"),
        ("Unknown", "Expired"),
        ("WaitingHuman", "WaitingDevice"),
        ("WaitingDevice", "WaitingHuman"),
        ("Unknown", "WaitingHuman"),
        ("Unknown", "WaitingDevice"),
    }
)


@dataclass(frozen=True)
class RunFacts:
    state: str
    deadline_at: datetime
    now: datetime
    cancelled: bool = False
    rejected: bool = False
    expired_wait: bool = False
    unknown_writes: int = 0
    ready_steps: int = 0
    inflight_steps: int = 0
    human_waits: int = 0
    device_waits: int = 0
    failed_steps: int = 0
    goal_verified: bool = False
    admission_verified: bool = False
    source_not_executed: bool = False
    recovery_impossible: bool = False


def reduce_run(facts: RunFacts) -> str:
    if facts.state in TERMINAL_STATES:
        return facts.state
    if facts.cancelled:
        result = "Cancelled"
    elif facts.now >= facts.deadline_at or facts.expired_wait:
        result = "Expired"
    elif facts.rejected:
        if facts.state == "Unknown":
            # 原写入未明时，撤权不能生成未执行或失败事实。
            return "Unknown"
        result = "Rejected"
    elif facts.state == "Created":
        if not facts.admission_verified:
            return "Created"
        result = "Running"
    elif facts.unknown_writes:
        result = "Unknown"
    elif facts.state == "Unknown" and facts.source_not_executed and facts.recovery_impossible:
        result = "Failed"
    elif facts.failed_steps and facts.recovery_impossible:
        result = "Failed"
    elif facts.ready_steps or facts.inflight_steps:
        result = "Running"
    elif facts.human_waits:
        result = "WaitingHuman"
    elif facts.device_waits:
        result = "WaitingDevice"
    elif facts.goal_verified:
        result = "Succeeded"
    elif facts.failed_steps:
        result = "Failed"
    else:
        raise ValueError("当前目标缺少可执行步骤、合法等待或完成依据")
    if result != facts.state and (facts.state, result) not in ALLOWED_TRANSITIONS:
        raise ValueError("当前事实不满足PRD允许的Run转换")
    return result
