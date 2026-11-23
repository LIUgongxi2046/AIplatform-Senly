import json
import os
import socket
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI
from senly.identity.simulation_environment import IdentityEnvironment

from deploy.database import require_success
from deploy.evidence import record_command
from deploy.preview_login import ADMIN, DEVELOPMENT, install_simulated_authorization, new_passwords
from deploy.simulation import write_private


def wait_tcp(host: str, port: int) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        for family, kind, protocol, _, address in socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM,
        ):
            with socket.socket(family, kind, protocol) as probe:
                if probe.connect_ex(address) == 0:
                    return
        time.sleep(0.1)
    raise TimeoutError("浏览器联调服务未在期限内启动")


def exercise_t14(
    application: FastAPI,
    identity: IdentityEnvironment,
    output: Path,
    requester_subject: str,
    approver_subject: str,
    consumer_subject: str,
    selected: dict[str, str],
    process_work: Callable[[], bool],
) -> None:
    root = Path.cwd()
    origin = str(identity.settings.web_origin).rstrip("/")
    output = output.resolve()
    if not output.is_relative_to(root / ".research_work"):
        raise ValueError("浏览器联调记录需要使用项目专用目录")
    output.mkdir(mode=0o700)
    private = output / "private"
    private.mkdir(mode=0o700)
    environment = {**os.environ, "SENLY_C05_SIMULATION_OUTPUT": str(output)}
    temporary = output / "temporary"
    temporary.mkdir(mode=0o700)
    environment["TMPDIR"] = str(temporary)
    build = output / "web-build"
    environment["SENLY_C05_WEB_BUILD"] = str(build)
    require_success(record_command(root, output, "web-build", (
        "npm", "run", "build", "--workspace", "@senly/web", "--", "--outDir", str(build),
    ), environment))
    port = urlsplit(origin).port
    if port is None:
        raise ValueError("T14浏览器联调需要专属HTTPS端口")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        backend_port = probe.getsockname()[1]
    require_success(record_command(root, output, "tls", (
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(private / "localhost-key.pem"),
        "-out", str(private / "localhost-cert.pem"),
        "-days", "1", "-subj", "/CN=localhost",
    ), environment))
    write_private(output / "joint-state.json", json.dumps({
        "environment_mode": "SIMULATED", "web_origin": origin,
        "backend_origin": f"http://127.0.0.1:{backend_port}",
    }).encode())
    write_private(private / "browser-session.json", json.dumps({
        "requester": DEVELOPMENT, "approver": ADMIN, "selected": selected,
    }).encode())
    passwords = new_passwords()
    subjects = {DEVELOPMENT: requester_subject, ADMIN: approver_subject}
    browser_accounts = {username: passwords[username] for username in subjects}
    write_private(private / "test-accounts.json", json.dumps(browser_accounts).encode())
    write_private(private / "tool-service-token", identity.token(sub=consumer_subject).encode())
    install_simulated_authorization(application, identity, (browser_accounts, subjects))

    backend = uvicorn.Server(uvicorn.Config(
        application, host="127.0.0.1", port=backend_port, log_level="error", access_log=False,
    ))
    thread = Thread(target=backend.run, daemon=True)

    def stop_backend() -> None:
        backend.should_exit = True
        thread.join(timeout=15)
        if thread.is_alive():
            raise TimeoutError("T14 联调后端尚未退出")

    def stop_frontend(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)

    stop = Event()

    def run_pending_work() -> None:
        while not stop.is_set():
            if not process_work():
                stop.wait(0.25)

    with ExitStack() as cleanup:
        thread.start()
        cleanup.callback(stop_backend)
        wait_tcp("127.0.0.1", backend_port)
        frontend_log = cleanup.enter_context((output / "frontend.log").open("wb"))
        frontend = subprocess.Popen(
            ("node", "tests/web/runtime-server.mjs"), cwd=root, env=environment,
            stdout=frontend_log, stderr=frontend_log,
        )
        cleanup.callback(stop_frontend, frontend)
        wait_tcp("localhost", port)
        workers = cleanup.enter_context(ThreadPoolExecutor(max_workers=1))
        work = workers.submit(run_pending_work)

        def stop_worker() -> None:
            stop.set()
            work.result(timeout=15)

        cleanup.callback(stop_worker)
        require_success(record_command(root, output, "browser", (
            "node", "--test", "--test-reporter=tap", "--test-timeout=180000",
            "tests/web/t14-authorized.check.mjs",
        ), environment))
