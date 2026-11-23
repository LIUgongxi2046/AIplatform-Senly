import argparse
import json
import os
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import UUID

import uvicorn
from fastapi import FastAPI
from httpx2 import Client
from pydantic import SecretStr
from senly.catalog.launch import PublishedWorkflowWorker
from senly.contracts.registry import SchemaRegistry
from senly.identity.application import create_application
from senly.identity.service import IdentityService
from senly.identity.simulation_environment import (
    IdentityEnvironment,
    capture_environment,
    restore_environment,
)
from senly.runtime.admission import (
    PUBLISHED_WORKFLOW_QUEUE,
    SCHEMA_DEBUG_REPORT,
    SimulatedManifestProvider,
)
from senly.runtime.cron import (
    CatalogCronDispatch,
    CronScheduler,
    CronWorker,
    PublishedCron,
    install_cron_worker,
)
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.schema_debug import SchemaDebug
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from senly.runtime.webhooks import webhook_router
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from starlette.testclient import TestClient

from deploy.simulation import (
    load_simulated_trigger_bindings,
    read_private,
    simulated_cron_executor,
    write_private,
)

ROOT = Path(__file__).parents[2]


@dataclass(frozen=True)
class PublishedStage:
    run_id: UUID
    run_status: str
    wait_id: UUID
    wait_status: str
    decision_ref: UUID | None
    step_id: UUID
    job_id: UUID
    job_status: str
    fence: int
    final_results: list[UUID] | None

    @property
    def identifiers(self) -> tuple[UUID, UUID, UUID, UUID]:
        return self.run_id, self.wait_id, self.step_id, self.job_id


def _read_stage(runtime: RunService, scope: RunScope) -> PublishedStage | None:
    with runtime.engine.begin() as connection:
        set_scope(connection, scope)
        row = connection.execute(text("""
            SELECT r.run_id,r.status AS run_status,w.wait_id,w.status AS wait_status,
                   w.decision_ref,w.step_id,j.job_id,j.status AS job_status,j.fence,
                   (SELECT array_agg(p.result_ref ORDER BY p.result_ref)
                    FROM runtime.result p
                    WHERE (p.environment_id,p.organization_id,p.run_id)
                        =(r.environment_id,r.organization_id,r.run_id)
                      AND p.schema_id=:schema AND p.content->>'passed'='true') AS final_results
            FROM runtime.run r JOIN runtime.wait w USING(environment_id,organization_id,run_id)
            JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id)
            WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
              AND r.run_id=:run_id AND r.admission ? 'published_workflow'
              AND w.kind='HUMAN' AND j.queue=:queue
              AND w.document->>'wake_condition_ref'='workflow-debug-review'
        """), {**scope.parameters(), "queue": PUBLISHED_WORKFLOW_QUEUE,
               "schema": SCHEMA_DEBUG_REPORT}).mappings().one_or_none()
    return None if row is None else PublishedStage(**row)


def await_process[T](
    read: Callable[[], T | None], name: str, stop: Event, worker: subprocess.Popen[bytes],
    *, timeout: float = 35,
) -> T:
    deadline = monotonic() + timeout
    while not stop.is_set() and monotonic() < deadline:
        if worker.poll() is not None:
            raise RuntimeError(f"执行进程提前终止，退出码 {worker.returncode}")
        observed = read()
        if observed is not None:
            return observed
        stop.wait(0.15)
    raise TimeoutError(f"等待{name}超出联调窗口")


@contextmanager
def _worker(
    directory: Path, organization: UUID, phase: str, stop: Event,
) -> Generator[subprocess.Popen[bytes]]:
    ready = directory / f"worker-{phase}-ready.json"
    with (directory / f"worker-{phase}.log").open("wb") as log:
        process = subprocess.Popen([
            sys.executable, "-m", "tests.acceptance.published_recovery",
            str(directory / "worker-identity.json"), str(organization), str(ready),
        ], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            ready_pid = await_process(
                lambda: json.loads(read_private(ready))["pid"] if ready.is_file() else None,
                "执行进程启动", stop, process, timeout=120,
            )
            assert ready_pid == process.pid
            yield process
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


def kill_process(process: subprocess.Popen[bytes]) -> int:
    assert process.poll() is None
    process.kill()
    assert process.wait(timeout=10) == -signal.SIGKILL
    return process.pid


@dataclass(frozen=True)
class ProviderRun:
    event_id: UUID
    run_id: UUID
    run_status: str
    job_ids: list[UUID]
    job_states: list[str]


@dataclass(frozen=True)
class ProviderRecovery:
    directory: Path
    environment: IdentityEnvironment
    engine: Engine
    organization: UUID
    trigger_id: UUID
    provider: str

    @contextmanager
    def receiver(self, phase: str) -> Generator[tuple[Client, int]]:
        checkpoint = self.directory / "worker-identity.json"
        ready = self.directory / f"provider-{phase}-ready.json"
        if phase == "receive":
            material = capture_environment(self.environment)
            write_private(checkpoint, material.get_secret_value().encode())
        log_path = self.directory / f"provider-{phase}.log"
        with socket.socket() as listener, log_path.open("wb") as log:
            listener.bind(("127.0.0.1", 0))
            destination = listener.getsockname()
            process = subprocess.Popen([
                sys.executable, "-m", "tests.acceptance.published_recovery", str(checkpoint),
                str(self.organization), str(ready), "--provider-listener", str(listener.fileno()),
            ], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
               pass_fds=(listener.fileno(),))
            try:
                def listening() -> bool | None:
                    with socket.socket() as probe:
                        return True if probe.connect_ex(destination) == 0 else None

                await_process(listening, "供应方接收进程启动", Event(), process)
                assert json.loads(read_private(ready))["pid"] == process.pid
                with Client(
                    base_url=f"http://127.0.0.1:{destination[1]}", trust_env=False, timeout=20,
                ) as client:
                    yield client, process.pid
                kill_process(process)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)

    def snapshot(self) -> list[ProviderRun]:
        with self.engine.connect() as connection:
            values = connection.execute(text("""
                SELECT e.event_id,r.run_id,r.status AS run_status,
                       array_agg(j.job_id ORDER BY j.job_id) AS job_ids,
                       array_agg(j.status ORDER BY j.job_id) AS job_states
                FROM runtime.trigger_event e JOIN runtime.run r
                  USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id)
                WHERE e.environment_id=:environment AND e.organization_id=:organization
                  AND e.trigger_id=:trigger AND e.external_event_id LIKE :provider
                  AND j.queue=:queue
                GROUP BY e.event_id,r.run_id,r.status ORDER BY e.event_id
            """), {
                "environment": self.environment.settings.environment_id,
                "organization": self.organization, "trigger": self.trigger_id,
                "provider": f"{self.provider}:%", "queue": PUBLISHED_WORKFLOW_QUEUE,
            }).mappings().all()
        return [ProviderRun(**row) for row in values]

    def finish(self, received: list[ProviderRun], receivers: tuple[int, int]) -> None:
        assert received and received == self.snapshot()
        assert all(run.run_status == "Running" and run.job_states == ["Ready"] for run in received)

        def completed() -> list[ProviderRun] | None:
            result = self.snapshot()
            return result if all(run.run_status == "Succeeded" for run in result) else None

        stop = Event()
        with _worker(self.directory, self.organization, "provider", stop) as worker:
            finished = await_process(completed, "供应方原 Run 完成", stop, worker)
            for original, result in zip(received, finished, strict=True):
                assert (original.event_id, original.run_id) == (result.event_id, result.run_id)
                assert set(original.job_ids) <= set(result.job_ids)
                assert set(result.job_states) == {"Completed"}
            assert len(set((*receivers, worker.pid))) == 3
            executor_pid = kill_process(worker)
        write_private(self.directory / "provider-process-recovery.json", json.dumps({
            "provider": self.provider, "receive_pid": receivers[0], "replay_pid": receivers[1],
            "worker_pid": executor_pid, "process_exit_code": -signal.SIGKILL,
            "received": [asdict(run) for run in received],
            "finished": [asdict(run) for run in finished],
        }, default=str).encode())


def verify_process_recovery(
    runtime: RunService, environment_id: UUID, organization_id: UUID, directory: Path, stop: Event,
) -> PublishedStage:
    accepted = directory / "published-agent-accepted.json"
    with _worker(directory, organization_id, "waiting", stop) as first:
        run_id = await_process(
            lambda: UUID(json.loads(read_private(accepted))["run_id"])
            if accepted.is_file() else None,
            "网页正式任务回执", stop, first,
        )
        scope = RunScope(environment_id, organization_id, run_id)

        def in_state(status: str) -> PublishedStage | None:
            stage = _read_stage(runtime, scope)
            return stage if stage is not None and stage.run_status == status else None

        waiting = await_process(lambda: in_state("WaitingHuman"), "原人工等待", stop, first)
        assert (waiting.wait_status, waiting.job_status, waiting.fence) == (
            "Pending", "Cancelled", 1,
        )
        assert waiting.decision_ref is None and waiting.final_results is None
        waiting_pid = kill_process(first)

    with _worker(directory, organization_id, "decision", stop) as second:
        second.send_signal(signal.SIGSTOP)

        def stopped() -> int | None:
            pid, status = os.waitpid(second.pid, os.WUNTRACED | os.WNOHANG)
            return pid if pid and os.WIFSTOPPED(status) else None

        assert await_process(stopped, "执行进程停止", stop, second) == second.pid
        original = _read_stage(runtime, scope)
        assert original == waiting
        write_private(directory / "published-agent-review-ready.json", b"{}")
        approved = await_process(lambda: in_state("Running"), "已提交的原决定", stop, second)
        assert approved.identifiers == waiting.identifiers
        assert (approved.wait_status, approved.job_status, approved.fence) == (
            "Resolved", "Ready", 1,
        )
        assert approved.decision_ref is not None and approved.final_results is None
        decision_pid = kill_process(second)

    with _worker(directory, organization_id, "resume", stop) as third:
        finished = await_process(lambda: in_state("Succeeded"), "同一任务的最终结果", stop, third)
        assert finished.identifiers == waiting.identifiers
        assert (finished.wait_status, finished.job_status, finished.fence) == (
            "Resolved", "Completed", 2,
        )
        assert finished.decision_ref == approved.decision_ref
        assert finished.final_results is not None and len(finished.final_results) == 1
        assert len({waiting_pid, decision_pid, third.pid}) == 3
        write_private(directory / "published-worker-recovery.json", json.dumps({
            "waiting": {"pid": waiting_pid, "exit_code": -signal.SIGKILL, **asdict(waiting)},
            "approved": {"pid": decision_pid, "exit_code": -signal.SIGKILL, **asdict(approved)},
            "finished": {"pid": third.pid, **asdict(finished)},
        }, default=str).encode())
        continuation = directory / "published-agent-continuation.json"
        linked = await_process(
            lambda: json.loads(read_private(continuation)) if continuation.is_file() else None,
            "网页续接结果", stop, third, timeout=140,
        )
        cancelled = _read_stage(runtime, RunScope(
            environment_id, organization_id, UUID(linked["original_run_id"]),
        ))
        resumed = _read_stage(runtime, RunScope(
            environment_id, organization_id, UUID(linked["resumed_run_id"]),
        ))
        assert cancelled is not None and cancelled.run_status == "Cancelled"
        assert resumed is not None and resumed.run_status == "Succeeded"
        assert resumed.final_results == [UUID(linked["final_result_ref"])]
        assert cancelled.step_id != resumed.step_id and cancelled.job_id != resumed.job_id
        return finished


def runtime_service(engine: Engine, schemas: SchemaRegistry) -> RunService:
    return RunService(StreamStore(engine, ResultStore(
        schemas.for_resource("urn:senly:lld:shared:1.0.0"),
        {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"},
    ), timedelta(hours=1)), SimulatedManifestProvider({}), mode="SIMULATED")


def main() -> None:
    parser = argparse.ArgumentParser(description="运行发布工作流的 SIMULATED 执行进程")
    parser.add_argument("identity", type=Path)
    parser.add_argument("organization", type=UUID)
    parser.add_argument("ready", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--catalog-cron", action="store_true")
    mode.add_argument("--provider-listener", type=int)
    args = parser.parse_args()
    identity_database = os.environ["SENLY_IDENTITY_DATABASE_URL"]
    runtime_database = make_url(os.environ["SENLY_TEST_DATABASE_URL"]).set(
        username="senly_c03_runtime",
    )
    checkpoint = SecretStr(read_private(args.identity).decode())
    restore_identity = contextmanager(restore_environment)
    with restore_identity(checkpoint, database_url=identity_database) as environment:
        engine = create_engine(runtime_database, hide_parameters=True)
        try:
            documents = {
                path.name: json.loads(path.read_text())
                for path in (ROOT / "design/lld").glob("*.schema.json")
                if path.name != "sample.schema.json"
            }
            schemas = SchemaRegistry(documents.pop("catalog.schema.json"), list(documents.values()))
            identity = IdentityService(
                environment.settings, environment.store, environment.http_client,
            )
            runtime = runtime_service(engine, schemas)
            workflow = SchemaDebug(runtime)
            if args.provider_listener is not None:
                app = create_application(
                    environment.settings, environment.store, environment.http_client,
                    environment.secret_provider,
                )
                schedules, receiver = load_simulated_trigger_bindings(
                    args.identity.parent, workflow, app.state.identity_service, args.organization,
                    provider_executor=lambda principal: simulated_cron_executor(
                        environment, identity, principal,
                    ),
                )
                if schedules or receiver is None:
                    raise ValueError("回调接收进程需要原签名事件部署配置")
                app.include_router(webhook_router(receiver))
                write_private(args.ready, json.dumps({"pid": os.getpid()}).encode())
                with socket.socket(fileno=args.provider_listener) as listener:
                    uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[listener])
                return
            if args.catalog_cron:
                app = FastAPI()
                app.state.identity_service = identity
                registrations: dict[UUID, PublishedCron] = {}
                scheduler = CronScheduler(
                    runtime, identity, registrations.__getitem__, workflow=workflow,
                )
                catalog = CatalogCronDispatch(
                    args.organization, lambda principal: simulated_cron_executor(
                        environment, identity, principal,
                    ),
                )
                install_cron_worker(app, runtime, CronWorker(scheduler, lambda: (), 1.0, catalog))
                with TestClient(app):
                    write_private(args.ready, json.dumps({"pid": os.getpid()}).encode())
                return
            worker = PublishedWorkflowWorker(workflow, identity)
            write_private(args.ready, json.dumps({"pid": os.getpid()}).encode())
            while True:
                if not worker.dispatch_once(environment.settings.environment_id, args.organization):
                    sleep(0.15)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
