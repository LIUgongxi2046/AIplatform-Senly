import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.engine import Engine

from senly.contracts.governance_upgrade_models import SandboxExecutionRecord
from senly.identity.models import TrustedExecutionContext

from .errors import reject
from .store import locked, sandbox_jobs, sandboxes, scope_filter, scoped_transaction, view


@dataclass(frozen=True)
class SimulationReceipt:
    exit_code: int
    cleaned: bool


class SimulatedIsolation:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise NotADirectoryError(self.root)

    def execute(self, job_id: UUID, timeout_sec: int, payload: bytes) -> SimulationReceipt:
        if not 10 <= timeout_sec <= 1800 or len(payload) > 1024 * 1024:
            raise ValueError("执行期限或输入大小超出模拟适配器范围")
        workspace = self.root / str(job_id)
        workspace.mkdir(mode=0o700)
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-S", str(Path(__file__).with_name("isolation_job.py"))],
                cwd=workspace, env={"PYTHONIOENCODING": "utf-8"}, input=payload,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout_sec,
            )
        finally:
            workspace.rmdir()
        return SimulationReceipt(result.returncode, self.cleaned(job_id))

    def cleaned(self, job_id: UUID) -> bool:
        return not os.path.lexists(self.root / str(job_id))

    def reclaim(self, job_id: UUID) -> None:
        if not self.cleaned(job_id):
            (self.root / str(job_id)).rmdir()


class SimulatedSandboxJobs:
    def __init__(self, engine: Engine, adapter: SimulatedIsolation, *, mode: str) -> None:
        if mode != "SIMULATED":
            raise ValueError("当前隔离适配器仅可在 SIMULATED 环境使用")
        self.engine = engine
        self.adapter = adapter

    def execute(self, context: TrustedExecutionContext, sandbox_id: UUID, run_id: UUID,
                step_id: UUID, job_id: UUID, payload: bytes) -> SandboxExecutionRecord:
        if context.resource_id != run_id or context.action != "harness.sandbox.execute":
            reject(403, "SANDBOX_RUN_SCOPE_DENIED", "当前授权不包含该运行的隔离作业")
        with scoped_transaction(self.engine, context) as connection:
            profile = locked(connection, sandboxes, sandboxes.c.sandbox_profile_id,
                             sandbox_id, context)
            if not profile["enabled"] or profile["runtime_kind"] != "OSS07_GVISOR_PY312":
                reject(422, "SANDBOX_PROFILE_UNAVAILABLE", "当前隔离配置无法受理该作业")
            connection.execute(sandbox_jobs.insert().values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                run_id=run_id, step_id=step_id, job_id=job_id, sandbox_profile_id=sandbox_id,
                cleanup_status="Pending",
            ))
        exit_code: int | None = None
        try:
            receipt = self.adapter.execute(job_id, profile["timeout_sec"], payload)
            exit_code = receipt.exit_code
        finally:
            cleaned = self.adapter.cleaned(job_id)
            with scoped_transaction(self.engine, context) as connection:
                row = connection.execute(update(sandbox_jobs).where(
                    scope_filter(sandbox_jobs, context), sandbox_jobs.c.job_id == job_id,
                ).values(
                    cleanup_status="Cleaned" if cleaned else "CleanupFailed",
                    exit_code=exit_code, finished_at=datetime.now(UTC),
                ).returning(*sandbox_jobs.c)).mappings().one()
        if not cleaned:
            reject(409, "SANDBOX_CLEANUP_FAILED", "隔离作业目录清理失败")
        if exit_code != 0:
            reject(422, "SANDBOX_NONZERO_EXIT", "隔离作业异常退出")
        return view(SandboxExecutionRecord, row)

    def reclaim(self, context: TrustedExecutionContext, job_id: UUID) -> SandboxExecutionRecord:
        if context.resource_id != job_id or context.action != "harness.sandbox.reclaim":
            reject(403, "SANDBOX_RECLAIM_DENIED", "强制回收需要治理权限")
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, sandbox_jobs, sandbox_jobs.c.job_id, job_id, context)
            if row["cleanup_status"] == "Cleaned":
                return view(SandboxExecutionRecord, row)
            if row["cleanup_status"] != "CleanupFailed":
                reject(409, "SANDBOX_JOB_NOT_FINISHED", "作业尚未结束")
            self.adapter.reclaim(job_id)
            updated = connection.execute(update(sandbox_jobs).where(
                scope_filter(sandbox_jobs, context), sandbox_jobs.c.job_id == job_id,
            ).values(cleanup_status="Cleaned").returning(*sandbox_jobs.c)).mappings().one()
            return view(SandboxExecutionRecord, updated)
