import json
import os
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any
from uuid import UUID, uuid4, uuid5

from httpx2 import Client, Request, Response
from senly.runtime.admission import SCHEMA_DEBUG_NODE
from sqlalchemy import text

from deploy.database import require_success
from deploy.evidence import record_command
from deploy.simulation import SimulationCheckpoint, read_private, write_private
from deploy.simulation_triggers import TriggerConfiguration, TriggerCredentials
from tests.acceptance.published_recovery import (
    ROOT,
    ProviderRecovery,
    ProviderRun,
    await_process,
    kill_process,
)


@dataclass(frozen=True)
class ProviderDelivery:
    recovery: ProviderRecovery
    send: Callable[[Client], tuple[Response, ...]]
    verify_registration: Callable[[Client], None] | None = None
    replay: Callable[[Client], tuple[Response, ...]] | None = None

    def send_to(self, client: Client) -> tuple[Request, ...]:
        if self.verify_registration is not None:
            self.verify_registration(client)
        return self._received(self.send(client))

    def replay_to(
        self, client: Client, requests: tuple[Request, ...], original: list[ProviderRun],
    ) -> None:
        if self.verify_registration is not None:
            self.verify_registration(client)
        responses = (tuple(client.send(request) for request in requests)
                     if self.replay is None else self.replay(client))
        assert len(self._received(responses)) == len(original)
        if self.recovery.provider == "github":
            (push,) = original
            (receipt,) = responses
            assert receipt.json() == {"event_id": str(push.event_id),
                                      "run_id": str(push.run_id), "replayed": True}
        assert self.recovery.snapshot() == original

    def _received(self, responses: tuple[Response, ...]) -> tuple[Request, ...]:
        expected = 202 if self.recovery.provider == "github" else 200
        for response in responses:
            assert response.status_code == expected, (self.recovery.provider, response.text)
        return tuple(response.request for response in responses)


@dataclass(frozen=True)
class ProviderDeployment:
    directory: Path
    port: int

    @classmethod
    def create(cls, directory: Path) -> "ProviderDeployment":
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            return cls(directory, reservation.getsockname()[1])

    @property
    def private(self) -> Path:
        return self.directory / "deployment" / "private"

    def checkpoint(self) -> SimulationCheckpoint:
        return SimulationCheckpoint.model_validate_json(
            read_private(self.private / "composition-checkpoint.json"),
        )

    @contextmanager
    def process(self, phase: str, *, resume: bool = True) -> Generator[tuple[Client, int]]:
        command = [
            sys.executable, "-m", "deploy.simulation", "--mode", "SIMULATED",
            "--port", str(self.port), "--web-origin", "https://localhost:15178",
            "--output", str(self.private.parent), "--policy-validity-seconds", "28800",
        ]
        if resume:
            command.append("--resume")
        destination = ("127.0.0.1", self.port)
        log_path = self.directory / f"composition-{phase}.log"
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            )
            try:
                def listening() -> bool | None:
                    with socket.socket() as probe:
                        return True if probe.connect_ex(destination) == 0 else None

                await_process(
                    listening, "常驻模拟部署启动", Event(), process, timeout=300 if resume else 600,
                )
                with Client(
                    base_url=f"http://127.0.0.1:{self.port}", trust_env=False, timeout=25,
                ) as client:
                    yield client, process.pid
                kill_process(process)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=20)

    def _install_bindings(self, deliveries: list[ProviderDelivery]) -> None:
        checkpoint = self.checkpoint()
        configs = [TriggerConfiguration.model_validate_json(read_private(
            item.recovery.directory / "trigger-bindings.json",
        )) for item in deliveries]
        keys = [TriggerCredentials.model_validate_json(read_private(
            item.recovery.directory / "trigger-credentials.json",
        )) for item in deliveries]
        assert all((item.environment_id, item.organization_id) == (
            checkpoint.environment_id, checkpoint.organization_id,
        ) for item in configs)
        assert len({group.consumer_id for group in keys}) == 1
        records = {entry.credential_ref: entry for group in keys for entry in group.credentials}
        config = TriggerConfiguration(
            version=1, environment_id=checkpoint.environment_id,
            organization_id=checkpoint.organization_id, cron=(),
            signed_events=tuple(item for group in configs for item in group.signed_events),
        )
        write_private(self.private / "trigger-bindings.json", config.model_dump_json().encode())
        write_private(self.private / "trigger-credentials.json", json.dumps({
            "version": 1, "consumer_id": str(keys[0].consumer_id),
            "credentials": [{**item.model_dump(mode="json"), "value": item.value.get_secret_value()}
                            for item in records.values()],
        }).encode())

    def verify(
        self, employee_headers: dict[str, str], deliveries: list[ProviderDelivery],
    ) -> None:
        assert {item.recovery.provider for item in deliveries} == {
            "github", "feishu", "wecom", "wecom-approval",
        }
        self._install_bindings(deliveries)
        assert all(item.recovery.snapshot() == [] for item in deliveries)

        def read(client: Client, run: ProviderRun) -> None:
            view = client.get(f"/api/v1/runs/{run.run_id}", headers=employee_headers)
            assert view.status_code == 200, view.text
            assert view.json()["execution_state"] == "Succeeded"
            ref = uuid5(run.run_id, SCHEMA_DEBUG_NODE)
            result = client.get(f"/api/v1/results/{ref}", headers=employee_headers)
            assert result.status_code == 200, result.text
            assert result.json()["content"]["workflow"]["output"] == {"day": "2026-11-29"}

        requests: list[tuple[Request, ...]] = []
        with self.process("receive") as (client, first_pid):
            for item in deliveries:
                requests.append(item.send_to(client))
            finished = [wait_for_provider_results(item, len(batch))
                        for item, batch in zip(deliveries, requests, strict=True)]
            for outcomes in finished:
                for run in outcomes:
                    read(client, run)

        with self.process("replay") as (client, second_pid):
            assert first_pid != second_pid
            for item, batch, original in zip(deliveries, requests, finished, strict=True):
                item.replay_to(client, batch, original)
                for run in original:
                    read(client, run)

        write_private(self.directory / "deployed-provider-recovery.json", json.dumps({
            "processes": [{"pid": pid, "exit_code": -signal.SIGKILL}
                          for pid in (first_pid, second_pid)],
            "events": [{"provider": item.recovery.provider, **asdict(run)}
                       for item, outcomes in zip(deliveries, finished, strict=True)
                       for run in outcomes],
        }, default=str).encode())

    def verify_continuations(
        self, session: Callable[[bool], dict[str, str]], deliveries: list[ProviderDelivery],
    ) -> None:
        assert {item.recovery.provider for item in deliveries} == {
            "github", "feishu", "wecom", "wecom-approval",
        }
        self._install_bindings(deliveries)
        assert all(item.recovery.snapshot() == [] for item in deliveries)
        browser = os.environ.get("SENLY_PROVIDER_CONTINUATION_BROWSER") == "1"
        headers = session(True)
        linked: list[tuple[ProviderDelivery, ProviderRun, dict[str, Any], str]] = []
        with self.process("receive") as (client, receive_pid):
            requests = [item.send_to(client) for item in deliveries]
            for item, batch in zip(deliveries, requests, strict=True):
                for original in wait_for_provider_results(item, len(batch), state="WaitingHuman"):
                    source = f"/api/v1/runs/{original.run_id}"
                    waiting = read_run_state(client, source, headers, "WaitingHuman")
                    cancelled = client.post(f"{source}/cancel", headers={
                        **headers, "Idempotency-Key": str(uuid4()),
                    }, json={"expected_version": waiting["version"], "reason": "取消原回调任务"})
                    assert cancelled.status_code == 200, cancelled.text
                    terminal = cancelled.json()["run"]
                    assert terminal["execution_state"] == "Cancelled"
                    route = f"{source}/continuations"
                    command = {"expected_version": terminal["version"], "reason": "继续原回调任务"}
                    key = str(uuid4())
                    if not linked:
                        listed = client.get("/api/v1/runs", headers=headers)
                        assert listed.status_code == 200, listed.text
                        visible = {run["run_id"] for run in listed.json()["items"]}
                        assert str(original.run_id) in visible
                        denied = session(False)
                        refused = client.post(route, headers={**denied, "Idempotency-Key": key},
                                              json=command)
                        assert refused.status_code == 403, refused.text
                        assert client.get(route, headers=denied).status_code == 403
                        headers = session(True)
                        missing = client.get(route, headers=headers)
                        assert missing.status_code == 200, missing.text
                        assert missing.json() is None
                    if browser and item.recovery.provider == "github":
                        submitted = self._browser_continuation("continue", headers, terminal)
                        accepted = client.get(route, headers=headers)
                        assert accepted.status_code == 200, accepted.text
                        child = accepted.json()
                        assert child["run_id"] == submitted["linked_run"]
                    else:
                        accepted = client.post(route, headers={**headers, "Idempotency-Key": key},
                                               json=command)
                        assert accepted.status_code == 202, accepted.text
                        child = accepted.json()
                        resumed = client.post(route, headers={**headers, "Idempotency-Key": key},
                                              json=command)
                        assert resumed.status_code == 202, resumed.text
                        assert resumed.json()["run_id"] == child["run_id"]
                    assert child["resumed_from_run_id"] == str(original.run_id)
                    assert child["manifest_id"] == terminal["manifest_id"]
                    assert child["run_id"] != str(original.run_id)
                    child_url = f"/api/v1/runs/{child['run_id']}"
                    read_run_state(client, child_url, headers, "WaitingHuman")
                    linked.append((item, original, terminal, child_url))
            cancelled_runs = [item.recovery.snapshot() for item in deliveries]
            assert all(row.run_status == "Cancelled" for batch in cancelled_runs for row in batch)

        evidence: list[dict[str, Any]] = []
        with self.process("replay") as (client, restart_pid):
            assert receive_pid != restart_pid
            for item, batch, outcomes in zip(deliveries, requests, cancelled_runs, strict=True):
                item.replay_to(client, batch, outcomes)
            for item, original, terminal, child_url in linked:
                child = read_run_state(client, child_url, headers, "WaitingHuman")
                waits = client.get(f"{child_url}/waits", headers=headers)
                assert waits.status_code == 200, waits.text
                (wait,) = waits.json()["items"]
                result_ref = uuid5(UUID(child["run_id"]), SCHEMA_DEBUG_NODE)
                if browser and item.recovery.provider == "github":
                    decision_id = self._browser_continuation("approve", headers, terminal, {
                        "run_id": child["run_id"], "wait_id": wait["wait_id"],
                        "result_ref": str(result_ref),
                    })["decision_id"]
                else:
                    decision = client.post(f"/api/v1/waits/{wait['wait_id']}/decisions", headers={
                        **headers, "Idempotency-Key": str(uuid4()),
                    }, json={"expected_version": wait["version"],
                             "parameter_hash": wait["parameter_hash"], "evidence_refs": [],
                             "decision": {"kind": "APPROVE"}})
                    assert decision.status_code == 201, decision.text
                    decision_id = decision.json()["decision_id"]
                read_run_state(client, child_url, headers, "Succeeded")
                original_url = f"/api/v1/runs/{original.run_id}"
                snapshot = client.get(original_url, headers=headers)
                assert snapshot.status_code == 200, snapshot.text
                assert snapshot.json()["execution_state"] == "Cancelled"
                assert snapshot.json()["version"] == terminal["version"]
                receipt = client.get(f"{original_url}/continuations", headers=headers)
                assert receipt.status_code == 200 and receipt.json()["run_id"] == child["run_id"]
                result_url = f"/api/v1/results/{result_ref}"
                result = client.get(result_url, headers=headers)
                assert result.status_code == 200, result.text
                workflow = result.json()["content"]["workflow"]
                assert workflow["output"] == {"day": "2026-11-29"}
                start = next(step for step in workflow["steps"] if step["node_id"] == "start")
                with item.recovery.engine.connect() as connection:
                    event = connection.execute(text("""
                        SELECT e.run_id, child.input->>'source_event_id' AS inherited_event,
                               cmd.result, prev.result_ref
                        FROM runtime.trigger_event e JOIN runtime.run child
                          USING(environment_id,organization_id)
                        JOIN runtime.command cmd ON (cmd.environment_id,cmd.organization_id)
                          =(e.environment_id,e.organization_id) AND cmd.run_id=e.run_id
                          AND cmd.operation_id='continueRun'
                        JOIN runtime.step prev ON (prev.environment_id,prev.organization_id)
                          =(e.environment_id,e.organization_id) AND prev.run_id=e.run_id
                          AND prev.node_key='start'
                        WHERE (e.environment_id,e.organization_id) = (:environment,:organization)
                          AND e.event_id=:event AND child.run_id=:child
                    """), {"environment": item.recovery.environment.settings.environment_id,
                           "organization": item.recovery.organization, "event": original.event_id,
                           "child": UUID(child["run_id"])}).one()
                assert str(event.run_id) == str(original.run_id)
                assert event.inherited_event == str(original.event_id)
                assert event.result["run_id"] == child["run_id"]
                assert event.result["trigger_event_id"] == str(original.event_id)
                assert event.result["trigger_event_run_id"] == str(original.run_id)
                assert start["state"] == "Skipped" and start["result_ref"] == str(event.result_ref)
                evidence.append({
                    "provider": item.recovery.provider, "event_id": original.event_id,
                    "original_run": original.run_id, "linked_run": child["run_id"],
                    "result_ref": result_ref, "decision_id": decision_id,
                    "reused_step_result": event.result_ref,
                })
            revoked = session(False)
            for row in evidence:
                for path in (
                    f"/api/v1/runs/{row['linked_run']}", f"/api/v1/results/{row['result_ref']}",
                    f"/api/v1/runs/{row['original_run']}/continuations",
                ):
                    assert client.get(path, headers=revoked).status_code == 403
            if browser:
                github_original, github_child = next(
                    (terminal, child_url.rsplit("/", 1)[-1])
                    for item, _, terminal, child_url in linked
                    if item.recovery.provider == "github"
                )
                self._browser_continuation("revoked", revoked, github_original, {
                    "run_id": github_child,
                })
            session(True)
        write_private(self.directory / "deployed-provider-continuations.json", json.dumps({
            "processes": [receive_pid, restart_pid], "continuations": evidence,
        }, default=str).encode())

    def _browser_continuation(
        self, phase: str, headers: dict[str, str], original: dict[str, Any],
        child: dict[str, str] | None = None,
    ) -> dict[str, str]:
        cookies = SimpleCookie(headers["Cookie"])
        origin = headers["Origin"]
        fixture = self.private / f"provider-continuation-{phase}.json"
        evidence = self.directory / f"provider-continuation-{phase}-browser.json"
        write_private(fixture, json.dumps({
            "phase": phase, "original": {"run_id": original["run_id"],
                                         "manifest_id": original["manifest_id"]},
            "child": child, "evidence": str(evidence),
            "cookies": [{"name": name, "value": cookies[name].value, "url": origin,
                         "secure": True, "httpOnly": name == "senly_session", "sameSite": "Lax"}
                        for name in ("senly_session", "senly_csrf")],
        }).encode())
        try:
            require_success(record_command(ROOT, self.directory, f"provider-browser-{phase}", (
                "node", "--test", "tests/web/runtime-provider-continuation.check.mjs",
            ), {**os.environ, "SENLY_C05_SIMULATION_OUTPUT": str(self.private.parent),
                "SENLY_PROVIDER_CONTINUATION_FIXTURE": str(fixture)}))
        finally:
            fixture.unlink()
        return json.loads(evidence.read_text())


def read_run_state(
    client: Client, path: str, headers: dict[str, str], state: str,
) -> dict[str, Any]:
    deadline = monotonic() + 45
    while monotonic() < deadline:
        response = client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        view = response.json()
        if view["execution_state"] == state:
            return view
        assert view["execution_state"] == "Running", view
        sleep(0.15)
    raise TimeoutError(f"常驻工作进程未将任务推进至 {state}")


def wait_for_provider_results(
    item: ProviderDelivery, count: int, *, state: str = "Succeeded",
) -> list[ProviderRun]:
    deadline = monotonic() + 35
    while monotonic() < deadline:
        rows = item.recovery.snapshot()
        assert len(rows) == count
        if all(row.run_status == state for row in rows):
            if state == "Succeeded":
                assert all(set(row.job_states) == {"Completed"} for row in rows)
            return rows
        sleep(0.15)
    raise TimeoutError("常驻工作进程未完成原回调 Run")
