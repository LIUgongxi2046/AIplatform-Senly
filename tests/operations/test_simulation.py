import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from deploy.backup import create_backup
from deploy.database import ManagedPostgres, create_runtime_roles, health_report, require_success
from deploy.evidence import RecordedCommand, digest_file, record_command, write_json_once
from deploy.simulation import SimulationSettings


def test_simulation_requires_explicit_mode_origin_and_project_directory() -> None:
    root = Path(__file__).resolve().parents[2]
    values = {
        "mode": "SIMULATED",
        "port": 18768,
        "web_origin": "https://localhost:15178",
        "output": root / ".research_work/verification/S008-C08/invalid",
    }
    with pytest.raises(ValidationError):
        SimulationSettings.model_validate({**values, "mode": "PRODUCTION"})
    with pytest.raises(ValueError, match="HTTPS localhost"):
        SimulationSettings.model_validate({**values, "web_origin": "http://localhost"}).prepare()
    with pytest.raises(ValueError, match="项目专用"):
        SimulationSettings.model_validate({**values, "output": root / "outside"}).prepare()


@pytest.mark.integration
def test_formal_simulation_uses_isolated_database_and_current_authority(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ)

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        return record_command(root, tmp_path, name, command, environment)

    database = ManagedPostgres(root, tmp_path, uuid4(), record)
    try:
        database.start()
        admin_url = database.url(database.admin).render_as_string(hide_password=False)
        environment["SENLY_DATABASE_URL"] = admin_url
        require_success(record("migrate", (sys.executable, "-m", "alembic", "upgrade", "head")))
        engine = create_engine(admin_url, hide_parameters=True)
        try:
            create_runtime_roles(engine, database.database_name)
            health = health_report(engine, root, database.database_name)
            assert health["forced_rls_tables"]
            write_json_once(tmp_path / "database-health.json", health)
            with engine.connect() as connection:
                role = connection.execute(
                    text(
                        "SELECT rolsuper,rolcreatedb,rolcreaterole,rolinherit,rolbypassrls "
                        "FROM pg_roles WHERE rolname='senly_fr12_identity'"
                    )
                ).one()
                assert not any(role)
                assert connection.scalar(
                    text(
                        "SELECT has_table_privilege('senly_fr12_identity',"
                        "'identity.membership','SELECT,INSERT,UPDATE,DELETE')"
                    )
                )
                assert not connection.scalar(
                    text("SELECT has_table_privilege('senly_fr12_identity','runtime.run','SELECT')")
                )
        finally:
            engine.dispose()
        environment["SENLY_TEST_DATABASE_URL"] = admin_url
        require_success(
            record(
                "membership-migration",
                (
                    sys.executable,
                    "-m",
                    "pytest",
                    "tests/integration/storage/test_membership_migration.py",
                    "--assert=plain",
                    "--basetemp=" + str(tmp_path / "membership-migration"),
                    "-q",
                ),
            )
        )
        environment["SENLY_IDENTITY_DATABASE_URL"] = database.url(
            "senly_c08_identity"
        ).render_as_string(hide_password=False)
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        output = tmp_path / "simulation"
        command = (
            sys.executable,
            "-m",
            "deploy.simulation",
            "--mode",
            "SIMULATED",
            "--port",
            str(port),
            "--web-origin",
            "https://localhost:15178",
            "--output",
            str(output),
        )
        with (tmp_path / "service.log").open("w") as log:
            process = subprocess.Popen(
                command, cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                startup_started = time.monotonic()
                deadline = startup_started + 120
                while True:
                    assert process.poll() is None, "正式SIMULATED服务提前退出"
                    with socket.socket() as probe:
                        ready = probe.connect_ex(("127.0.0.1", port)) == 0
                    if ready:
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("正式SIMULATED服务没有及时接受连接")
                    time.sleep(0.1)
                write_json_once(
                    tmp_path / "service-startup.json",
                    {
                        "data_mode": "SIMULATED",
                        "host": "127.0.0.1",
                        "port": port,
                        "elapsed_seconds": time.monotonic() - startup_started,
                        "development_wait_limit_seconds": 120,
                    },
                )
                private = output / "private"
                session_path = private / "browser-session.json"
                assert private.stat().st_mode & 0o777 == 0o700
                assert session_path.stat().st_mode & 0o777 == 0o600
                session = json.loads(session_path.read_text())
                assert all(item["secure"] for item in session["cookies"])
                state = json.loads((output / "joint-state.json").read_text())
                with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
                    assert client.get("/api/v1/session").status_code == 401
                    response = client.post("/__simulation/control", json={"operation": "state"})
                    assert response.status_code == 422
                    response = client.post(
                        "/__simulation/control",
                        json={"operation": "state"},
                        headers={"X-Simulation-Control": "invalid"},
                    )
                    assert response.status_code == 403
                    csrf = next(
                        item["value"] for item in session["cookies"] if item["name"] == "senly_csrf"
                    )
                    headers = {
                        "X-Simulation-Control": session["control_secret"],
                        "Origin": "https://localhost:15178",
                        "X-CSRF-Token": csrf,
                    }
                    client.cookies.update(
                        {item["name"]: item["value"] for item in session["cookies"]}
                    )
                    assert client.get("/api/v1/session").status_code == 200
                    snapshot = f"/api/v1/runs/{state['run_id']}/snapshot"
                    assert client.get(snapshot).status_code == 200
                    for operation in (
                        "append",
                        "append_many",
                        "wire_duplicate",
                        "wire_gap",
                        "step_running",
                    ):
                        response = client.post(
                            "/__simulation/control",
                            json={
                                "operation": operation,
                                "text": "SIMULATED实际HTTP增量",
                                "count": 2,
                            },
                            headers=headers,
                        )
                        assert response.status_code == 200
                    response = client.post(
                        "/__simulation/control", json={"operation": "revoke"}, headers=headers
                    )
                    assert response.status_code == 200
                    assert client.get(snapshot).status_code == 403
                    client.cookies.clear()
                    response = client.post(
                        "/__simulation/control", json={"operation": "restore"}, headers=headers
                    )
                    assert response.status_code == 200
                    client.cookies.update(
                        {item["name"]: item["value"] for item in session["cookies"]}
                    )
                    assert client.get(snapshot).status_code == 200
                    for operation in (
                        "new_run",
                        "new_short_run",
                        "switch_secondary",
                        "switch_primary",
                        "disconnect_streams",
                    ):
                        response = client.post(
                            "/__simulation/control", json={"operation": operation}, headers=headers
                        )
                        assert response.status_code == 200
                        session = json.loads(session_path.read_text())
                        client.cookies.update(
                            {item["name"]: item["value"] for item in session["cookies"]}
                        )
                        headers["X-CSRF-Token"] = next(
                            item["value"]
                            for item in session["cookies"]
                            if item["name"] == "senly_csrf"
                        )
            finally:
                process.terminate()
                process.wait(timeout=15)
        assert not (output / "private/browser-session.json").exists()
        backup = create_backup(
            root, tmp_path / "backup", database.url(database.admin), database.database_name
        )
        assert backup.archive_sha256 == digest_file(tmp_path / "backup/database.dump")
        assert backup.restoration_status == "NOT_RUN"
    finally:
        database.stop()
