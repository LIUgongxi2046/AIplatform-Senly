import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from httpx_sse import connect_sse
from pydantic import SecretStr, TypeAdapter, ValidationError
from sqlalchemy import create_engine, text

from deploy.backup import create_backup
from deploy.database import ManagedPostgres, create_runtime_roles, health_report, require_success
from deploy.evidence import RecordedCommand, digest_file, record_command, write_json_once
from deploy.real_model_adapter import load_default_test_model_configs
from deploy.simulation import SimulationCheckpoint, SimulationSettings, read_private, write_private
from deploy.simulation_cursor_keys import CursorConsumer, LEGACY_CURSOR_ORDER, restore_cursor_keys
from tests.integration.cases.test_case_workbench import finance_profile


_DEFAULT_LIBREOFFICE_CANDIDATE = Path(
    "/Users/liuhaoxian/.cache/codex-runtimes/codex-primary-runtime/dependencies/"
    "native/libreoffice-headless/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice"
)


def _resolve_office_render_assets(root: Path, environment: dict[str, str]) -> tuple[str, str]:
    executable = environment.get("SENLY_SIMULATED_DOCX_EXECUTABLE")
    if not executable and _DEFAULT_LIBREOFFICE_CANDIDATE.is_file():
        executable = str(_DEFAULT_LIBREOFFICE_CANDIDATE)
        environment["SENLY_SIMULATED_DOCX_EXECUTABLE"] = executable
    manifest = environment.get("SENLY_SIMULATED_DOCX_FONT_MANIFEST")
    default_manifest = (
        root / ".research_work/verification/S008-C01/office-rendering-20261112-2/fonts-manifest.json"
    )
    if not manifest and default_manifest.is_file():
        manifest = str(default_manifest)
        environment["SENLY_SIMULATED_DOCX_FONT_MANIFEST"] = manifest
    if not executable or not manifest or not Path(executable).is_file() or not Path(manifest).is_file():
        pytest.skip("当前环境未提供 Office 渲染可执行文件或字体清单")
    return executable, manifest


def select_notification_scope(
    client: httpx.Client, state: dict[str, str], headers: dict[str, str], key: str
) -> dict[str, object]:
    current = client.get("/api/v1/session").json()
    membership = current["memberships"][0]
    prior = current["current_scope"]
    response = client.post(
        "/api/v1/session/scope",
        json={
            "environment_id": state["environment_id"],
            "organization_id": state["organization_id"],
            "membership_id": membership["membership_id"],
            "position_id": membership["position_id"],
            "purpose": state["purpose"], "policy_version": current["policy_version"],
            "expected_scope_version": None if prior is None else prior["scope_version"],
        },
        headers={**headers, "Idempotency-Key": key},
    )
    assert response.status_code == 200, response.text
    return response.json()["current_scope"]


def revoke_notification_run_read(admin_url: str, state: dict[str, str], run_id: str) -> None:
    engine = create_engine(admin_url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE identity.resource_grant SET revoked_at=statement_timestamp()
                WHERE environment_id=:environment AND organization_id=:organization
                  AND principal_id=:principal AND resource_id=:source
                  AND action='run.read' AND revoked_at IS NULL
                RETURNING grant_id
            """), {
                "environment": state["environment_id"],
                "organization": state["organization_id"],
                "principal": state["principal_id"],
                "source": run_id,
            }).scalar_one()
    finally:
        engine.dispose()


def runtime_object_counts(admin_url: str, state: dict[str, str]) -> tuple[int, int]:
    engine = create_engine(admin_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT (SELECT count(*) FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization),"
                    "(SELECT count(*) FROM runtime.job WHERE environment_id=:environment "
                    "AND organization_id=:organization)"
                ),
                {
                    "environment": state["environment_id"],
                    "organization": state["organization_id"],
                },
            ).one()
            return int(row[0]), int(row[1])
    finally:
        engine.dispose()


def assert_simulated_upload_uses_current_source_and_original_job(
    client: httpx.Client,
    admin_url: str,
    state: dict[str, str],
    headers: dict[str, str],
    output: Path,
) -> None:
    started = datetime.now(UTC)
    content = "# SIMULATED同源上传\n\n用于验证原件、来源及原解析任务。\n".encode()
    checksum = hashlib.sha256(content).hexdigest()
    body = {
        "name": "SIMULATED-joint-upload.md",
        "media_type": "text/markdown",
        "size": str(len(content)),
        "checksum": checksum,
        "purpose": state["purpose"],
    }
    create_headers = {**headers, "Idempotency-Key": "SIMULATED-joint-upload-create"}
    with httpx.Client(base_url=client.base_url, timeout=30, trust_env=False) as anonymous:
        denied = anonymous.post("/api/v1/uploads", json=body, headers=create_headers)
        assert denied.status_code == 401, denied.text
    created = client.post("/api/v1/uploads", json=body, headers=create_headers)
    assert created.status_code == 201, created.text
    upload = created.json()
    repeated = client.post("/api/v1/uploads", json=body, headers=create_headers)
    assert repeated.status_code == 201 and repeated.json() == upload
    upload_id = upload["upload_id"]
    uploaded = client.put(
        f"/api/v1/uploads/{upload_id}/content",
        content=content,
        headers={**headers, "Content-Type": "text/markdown"},
    )
    assert uploaded.status_code == 204, uploaded.text
    invalid = client.post(
        f"/api/v1/uploads/{upload_id}/complete",
        json={"checksum": "0" * 64},
        headers={**headers, "Idempotency-Key": "SIMULATED-joint-upload-invalid"},
    )
    assert invalid.status_code == 422, invalid.text
    before_counts = runtime_object_counts(admin_url, state)
    completion_headers = {**headers, "Idempotency-Key": "SIMULATED-joint-upload-complete"}
    completed = client.post(
        f"/api/v1/uploads/{upload_id}/complete",
        json={"checksum": checksum},
        headers=completion_headers,
    )
    assert completed.status_code == 202, completed.text
    repeated_completion = client.post(
        f"/api/v1/uploads/{upload_id}/complete",
        json={"checksum": checksum},
        headers=completion_headers,
    )
    assert repeated_completion.status_code == 202
    assert repeated_completion.json() == completed.json()
    after_counts = runtime_object_counts(admin_url, state)
    assert after_counts == (before_counts[0] + 1, before_counts[1] + 1)
    result = completed.json()
    engine = create_engine(admin_url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            actual = (
                connection.execute(
                    text(
                        "SELECT u.document_id,u.document_version,u.job_id,j.run_id,j.step_id,"
                        "j.status AS job_status,r.status AS run_status,d.source_id,d.checksum "
                        "FROM content.upload_session u JOIN runtime.job j "
                        "ON (j.environment_id,j.organization_id,j.job_id)="
                        "(u.environment_id,u.organization_id,u.job_id) JOIN runtime.run r "
                        "ON (r.environment_id,r.organization_id,r.run_id)="
                        "(j.environment_id,j.organization_id,j.run_id) "
                        "JOIN runtime.step s "
                        "ON (s.environment_id,s.organization_id,s.run_id,s.step_id)="
                        "(j.environment_id,j.organization_id,j.run_id,j.step_id) "
                        "JOIN knowledge.document_version d "
                        "ON (d.environment_id,d.organization_id,d.doc_id,d.doc_version)="
                        "(u.environment_id,u.organization_id,u.document_id,u.document_version) "
                        "WHERE u.environment_id=:environment AND u.organization_id=:organization "
                        "AND u.upload_id=:upload"
                    ),
                    {
                        "environment": state["environment_id"],
                        "organization": state["organization_id"],
                        "upload": upload_id,
                    },
                )
                .mappings()
                .one()
            )
            assert str(actual["document_id"]) == result["document_id"]
            assert str(actual["document_version"]) == result["version"]
            assert str(actual["job_id"]) == result["job_id"]
            assert actual["checksum"] == checksum
            assert actual["job_status"] == "Ready" and actual["run_status"] == "Running"
            changed = connection.execute(
                text(
                    "UPDATE content.source_current SET active=false,revision=revision+1 "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND source_id=:source"
                ),
                {
                    "environment": state["environment_id"],
                    "organization": state["organization_id"],
                    "source": actual["source_id"],
                },
            )
            assert changed.rowcount == 1
        try:
            revoked = client.post(
                f"/api/v1/uploads/{upload_id}/complete",
                json={"checksum": checksum},
                headers=completion_headers,
            )
            assert revoked.status_code == 403, revoked.text
        finally:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE content.source_current SET active=true,revision=revision+1 "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND source_id=:source"
                    ),
                    {
                        "environment": state["environment_id"],
                        "organization": state["organization_id"],
                        "source": actual["source_id"],
                    },
                )
        write_json_once(
            output,
            {
                "environment_mode": "SIMULATED",
                "started_at": started.isoformat(),
                "finished_at": datetime.now(UTC).isoformat(),
                "upload_id": upload_id,
                "document_id": result["document_id"],
                "document_version": result["version"],
                "run_id": str(actual["run_id"]),
                "step_id": str(actual["step_id"]),
                "job_id": result["job_id"],
                "checksum": checksum,
                "anonymous_status": denied.status_code,
                "invalid_checksum_status": invalid.status_code,
                "revoked_source_status": revoked.status_code,
                "original_completion_replayed": True,
                "new_run_count": after_counts[0] - before_counts[0],
                "new_job_count": after_counts[1] - before_counts[1],
                "result": "PASS",
            },
        )
    finally:
        engine.dispose()


def assert_model_read_rejects_concurrent_logout(
    client: httpx.Client,
    admin_url: str,
    environment_id: str,
    headers: dict[str, str],
    output: Path,
) -> None:
    started = datetime.now(UTC)
    digest = hashlib.sha256(client.cookies["senly_session"].encode()).hexdigest()
    engine = create_engine(admin_url, hide_parameters=True)
    try:
        with engine.begin() as blocker:
            locked = blocker.execute(
                text(
                    "SELECT principal_id FROM identity.session WHERE environment_id=:environment "
                    "AND session_digest=:digest FOR UPDATE"
                ),
                {"environment": environment_id, "digest": digest},
            ).scalar_one()
            assert locked is not None
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:

                def await_blocked(role: str) -> int:
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        pid = observer.execute(
                            text(
                                "SELECT pid FROM pg_stat_activity WHERE usename=:role "
                                "AND datname=current_database() AND wait_event_type='Lock' "
                                "AND cardinality(pg_blocking_pids(pid))>0"
                            ),
                            {"role": role},
                        ).scalar_one_or_none()
                        if pid is not None:
                            return int(pid)
                        time.sleep(0.02)
                    raise TimeoutError("并发身份检查没有进入预期数据库等待 " + role)

                with ThreadPoolExecutor(max_workers=2) as executor:
                    try:
                        logout = executor.submit(
                            client.post, "/api/v1/auth/logout", headers=headers, timeout=40
                        )
                        logout_pid = await_blocked("senly_c08_identity")
                        listing = executor.submit(client.get, "/api/v1/models", timeout=40)
                        read_pid = await_blocked("senly_fr07_gateway")
                        assert not logout.done() and not listing.done()
                    finally:
                        blocker.commit()
                    logout_response = logout.result(timeout=45)
                    read_response = listing.result(timeout=45)
                    assert logout_response.status_code == 204
                    assert read_response.status_code == 401
                    assert read_response.json()["code"] == "SESSION_REVOKED"
                    write_json_once(
                        output,
                        {
                            "environment_mode": "SIMULATED",
                            "started_at": started.isoformat(),
                            "finished_at": datetime.now(UTC).isoformat(),
                            "logout_backend_pid": logout_pid,
                            "model_read_backend_pid": read_pid,
                            "logout_status": logout_response.status_code,
                            "model_read_status": read_response.status_code,
                            "model_read_code": read_response.json()["code"],
                            "result": "PASS",
                        },
                    )
    finally:
        engine.dispose()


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
    with pytest.raises(ValidationError, match="同时提供"):
        SimulationSettings.model_validate(
            {**values, "upload_docx_executable": root / "office-executable"}
        )
    with pytest.raises(ValidationError, match="预览账号"):
        SimulationSettings.model_validate({**values, "demo_data": True})


def test_simulation_policy_validity_is_explicit_and_positive() -> None:
    values = {
        "mode": "SIMULATED",
        "port": 18768,
        "web_origin": "https://localhost:15178",
        "output": Path(__file__).resolve().parents[2]
        / ".research_work/verification/S008-C08/validity",
    }
    assert SimulationSettings.model_validate(values).policy_validity_seconds == 3600
    assert (
        SimulationSettings.model_validate(
            {**values, "policy_validity_seconds": 28800}
        ).policy_validity_seconds
        == 28800
    )
    with pytest.raises(ValidationError):
        SimulationSettings.model_validate({**values, "policy_validity_seconds": 0})


def test_simulation_models_only_does_not_read_local_credentials(tmp_path: Path) -> None:
    (tmp_path / ".env").write_bytes(b"\xff")
    (tmp_path / "Senly-key.md").write_bytes(b"\xff")
    local_provider = "http://127.0.0.1:8768/__simulation/provider/"

    configs = load_default_test_model_configs(
        tmp_path,
        local_provider_url=local_provider,
        simulation_models_only=True,
    )

    assert [(config.provider, config.base_url) for config in configs] == [
        ("senly-simulated", local_provider),
    ]


def test_simulation_checkpoint_accepts_cursor_keys_by_consumer() -> None:
    field = SimulationCheckpoint.model_fields["cursor_keys"]
    keys = {
        name: SecretStr(uuid4().hex)
        for name in (
            "runtime", "model_directory", "case_lists", "identity_directory",
            "notifications", "notification_worker", "case_notifications", "assets",
            "access_grants", "quality",
        )
    }
    assert TypeAdapter(field.annotation).validate_python(keys) == keys


def test_simulation_cursor_key_recovery_preserves_legacy_bindings() -> None:
    original = restore_cursor_keys(None)
    legacy = tuple(original[name] for name in LEGACY_CURSOR_ORDER[:-1])
    recovered = restore_cursor_keys(legacy)
    assert set(recovered) == set(CursorConsumer)
    assert all(recovered[name] == original[name] for name in LEGACY_CURSOR_ORDER[:-1])
    assert recovered[CursorConsumer.ACCESS_GRANTS] != original[CursorConsumer.ACCESS_GRANTS]
    previous = {name: original[name] for name in LEGACY_CURSOR_ORDER}
    for old in (tuple(previous.values()), previous):
        migrated = restore_cursor_keys(old)
        assert all(migrated[name] == saved for name, saved in previous.items())
        assert migrated[CursorConsumer.QUALITY] not in previous.values()
        assert restore_cursor_keys(migrated) == migrated
    assert restore_cursor_keys(dict(reversed(tuple(recovered.items())))) == recovered
    with pytest.raises(ValueError, match="历史游标密钥记录"):
        restore_cursor_keys(legacy[:-1])
    del recovered[CursorConsumer.ASSETS]
    with pytest.raises(ValueError, match="游标密钥与当前消费服务不一致"):
        restore_cursor_keys(recovered)


def test_simulation_resume_requires_original_private_directory(tmp_path: Path) -> None:
    output = tmp_path / "simulation-resume"
    private = output / "private"
    private.mkdir(mode=0o700, parents=True)
    values = {
        "mode": "SIMULATED", "port": 18768,
        "web_origin": "https://localhost:15178", "output": output, "resume": True,
    }
    assert SimulationSettings.model_validate(values).prepare() == private
    private.chmod(0o755)
    with pytest.raises(PermissionError):
        SimulationSettings.model_validate(values).prepare()
    private.chmod(0o700)
    link = tmp_path / "simulation-link"
    link.symlink_to(output, target_is_directory=True)
    with pytest.raises(ValueError):
        SimulationSettings.model_validate({**values, "output": link}).prepare()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("with_content", "deferred", "all_day", "revoke_policy"),
    [(False, False, False, False), (True, False, False, False),
     (False, True, False, False), (False, False, True, False), (False, True, False, True)],
)
def test_simulation_resumes_original_session_and_run_after_process_exit(
    tmp_path: Path, with_content: bool, deferred: bool, all_day: bool, revoke_policy: bool
) -> None:
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ)

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        return record_command(root, tmp_path, name, command, environment)

    database = ManagedPostgres(root, tmp_path, uuid4(), record)
    process: subprocess.Popen[str] | None = None
    try:
        database.start()
        admin_url = database.url(database.admin).render_as_string(hide_password=False)
        environment["SENLY_DATABASE_URL"] = admin_url
        environment["SENLY_TEST_DATABASE_URL"] = admin_url
        environment["SENLY_IDENTITY_DATABASE_URL"] = database.url(
            "senly_c08_identity"
        ).render_as_string(hide_password=False)
        require_success(record("migrate", (sys.executable, "-m", "alembic", "upgrade", "head")))
        engine = create_engine(admin_url, hide_parameters=True)
        try:
            create_runtime_roles(engine, database.database_name)
        finally:
            engine.dispose()
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        output = tmp_path / "simulation"
        command = (
            sys.executable, "-m", "deploy.simulation", "--mode", "SIMULATED",
            "--port", str(port), "--web-origin", "https://localhost:15178",
            "--output", str(output), "--policy-validity-seconds", "28800",
        )
        if with_content:
            docx_executable, font_manifest = _resolve_office_render_assets(root, environment)
            command += (
                "--upload-docx-executable", docx_executable,
                "--upload-font-manifest", font_manifest,
            )

        def wait_ready() -> None:
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                assert process is not None and process.poll() is None
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", port)) == 0:
                        return
                time.sleep(0.1)
            raise TimeoutError("正式SIMULATED服务没有及时接受连接")

        with (tmp_path / "service.log").open("w") as log:
            process = subprocess.Popen(
                command, cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT, text=True
            )
            wait_ready()
            state = json.loads((output / "joint-state.json").read_text())
            duplicate_owner = subprocess.run(
                (*command, "--resume"), cwd=root, env=environment,
                stdout=log, stderr=subprocess.STDOUT, timeout=300, check=False,
            )
            assert duplicate_owner.returncode != 0
            log.flush()
            assert "BlockingIOError" in (tmp_path / "service.log").read_text()
            browser = json.loads((output / "private/browser-session.json").read_text())
            if environment.get("SENLY_R01_TECHNICAL_BROWSER") == "1":
                trigger = output / "technical-run-revoke.json"
                revoked = output / "technical-run-revoked.json"
                with ThreadPoolExecutor(max_workers=1) as executor:
                    technical_browser = executor.submit(record_command, root, tmp_path,
                        "technical-runs-browser", (
                            "node", "--test", "tests/web/technical-run-directory.check.mjs",
                        ), {**environment, "SENLY_C05_SIMULATION_OUTPUT": str(output)},
                    )
                    deadline = time.monotonic() + 150
                    while not trigger.exists() and not technical_browser.done():
                        if time.monotonic() >= deadline:
                            raise TimeoutError("技术运行浏览器未开始来源撤权检查")
                        time.sleep(0.05)
                    if trigger.exists():
                        application = UUID(json.loads(trigger.read_bytes())["application_id"])
                        grants = create_engine(admin_url, hide_parameters=True)
                        try:
                            with grants.begin() as connection:
                                connection.execute(text("""
                                    UPDATE identity.resource_grant
                                    SET revoked_at=statement_timestamp()
                                    WHERE environment_id=:environment
                                      AND organization_id=:organization
                                      AND principal_id=:principal AND resource_id=:application
                                      AND action='application.debug' AND revoked_at IS NULL
                                    RETURNING grant_id
                                """), {
                                    "environment": state["environment_id"],
                                    "organization": state["organization_id"],
                                    "principal": state["principal_id"],
                                    "application": application,
                                }).scalar_one()
                        finally:
                            grants.dispose()
                        write_json_once(revoked, {"committed_at": datetime.now(UTC).isoformat()})
                    require_success(technical_browser.result())
                assert revoked.is_file()
                return
            cookies = {item["name"]: item["value"] for item in browser["cookies"]}
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as login_client:
                denied_access = login_client.post(
                    "/api/v1/resource-authorizations",
                    json={"boundary": {"subject_kind": "EMPLOYEE",
                          "subject_id": state["principal_id"], "resource_kind": "RUN",
                          "resource_id": state["run_id"], "resource_revision": "1",
                          "actions": ["run.read"], "scope_ref": state["organization_id"],
                          "purpose": state["purpose"],
                          "valid_from": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
                          "expires_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                          "source_permission_ref": None},
                          "approver_id": state["secondary_principal_id"],
                          "policy_ref": state["organization_id"],
                          "separation_policy_ref": state["organization_id"],
                          "replaces_grant_id": None, "reason": "SIMULATED匿名请求检查"},
                    headers={"Idempotency-Key": "resume-anonymous-access"},
                )
                assert denied_access.status_code == 401
                login = login_client.get("/api/v1/auth/login", follow_redirects=False)
                assert login.status_code == 302
                authorization = httpx.URL(login.headers["location"])
                issued = login_client.get(
                    authorization.path, params=authorization.params, follow_redirects=False
                )
                assert issued.status_code == 302
                callback = httpx.URL(issued.headers["location"])
                binding = "; ".join(
                    f"{cookie.name}={cookie.value}" for cookie in login_client.cookies.jar
                )
            headers = {
                "X-Simulation-Control": browser["control_secret"],
                "Origin": "https://localhost:15178",
                "X-CSRF-Token": cookies["senly_csrf"],
            }
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", cookies=cookies,
                timeout=150 if deferred else 15,
                trust_env=False,
            ) as client:
                before = client.get("/api/v1/session")
                assert before.status_code == 200
                waiting = client.post(
                    "/__simulation/control", json={"operation": "create_human_wait"},
                    headers=headers,
                )
                assert waiting.status_code == 200, waiting.text
                run_id = waiting.json()["run_id"]
                waits = client.get(f"/api/v1/runs/{run_id}/waits")
                assert waits.status_code == 200, waits.text
                (wait,) = waits.json()["items"]
                assert wait["wait_id"] == waiting.json()["wait_id"]
                assert wait["object_id"] == run_id
                assert wait["question"] == "确认继续模拟计算"
                assert client.post(
                    "/__simulation/control",
                    json={"operation": "grant_notification_worker_run",
                          "text": waiting.json()["run_id"]}, headers=headers,
                ).status_code == 200
                policies = json.loads((output / "notification-policies.json").read_text())
                quiet_now = datetime.now(UTC)
                quiet = {
                    "enabled": deferred or all_day,
                    "start": (quiet_now - timedelta(minutes=1)).strftime("%H:%M"),
                    "end": (
                        (quiet_now - timedelta(minutes=1)).strftime("%H:%M") if all_day
                        else (quiet_now + timedelta(minutes=2)).strftime("%H:%M")
                    ),
                    "timezone": "UTC",
                }
                saved = client.post(
                    "/api/v1/notifications",
                    json={"kind": "NOTIFICATION_SETTINGS", "definition": {
                        "enabled_event_types": ["HUMAN_REQUIRED"], "channels": ["WORKBENCH"],
                        "quiet_hours": quiet,
                        "hide_body_when_locked": True, "public_device_presence_only": True,
                        **policies["references"],
                    }},
                    headers={**headers, "Idempotency-Key": "resume-settings"},
                )
                assert saved.status_code == 201, saved.text
                selected_scope = select_notification_scope(client, state, headers, "resume-scope")
                models = client.get("/api/v1/models")
                assert models.status_code == 200, models.text
                model_export = client.post(
                    "/api/v1/models/export",
                    json={"filters": {"search": None, "owner_id": None, "status": None},
                          "as_of": models.json()["as_of"], "purpose": state["purpose"],
                          "expected_scope_version": selected_scope["scope_version"]},
                    headers={**headers, "Idempotency-Key": "resume-model-export"},
                )
                assert model_export.status_code == 202, model_export.text
                model_export_id = model_export.json()["export_id"]
                deadline = time.monotonic() + 20
                while True:
                    exported = client.get(f"/api/v1/models/export/{model_export_id}")
                    assert exported.status_code == 200, exported.text
                    if exported.json()["state"] == "Ready":
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("原模型目录导出没有完成")
                    time.sleep(0.1)
                assert client.get(
                    f"/api/v1/runs/{model_export.json()['run_id']}"
                ).status_code == 200
                assert client.get(
                    f"/api/v1/models/export/{model_export_id}/content"
                ).status_code == 200
                result_url = f"/api/v1/results/{exported.json()['result_ref']}"
                assert client.get(result_url).status_code == 200
                if with_content:
                    document = "# SIMULATED恢复原件\n\n原内容持续可读取。\n".encode()
                    checksum = hashlib.sha256(document).hexdigest()
                    upload = client.post(
                        "/api/v1/uploads",
                        json={"name": "resume.md", "media_type": "text/markdown",
                              "size": str(len(document)), "checksum": checksum,
                              "purpose": state["purpose"]},
                        headers={**headers, "Idempotency-Key": "resume-upload"},
                    )
                    assert upload.status_code == 201, upload.text
                    upload_id = upload.json()["upload_id"]
                    assert client.put(
                        f"/api/v1/uploads/{upload_id}/content", content=document,
                        headers={**headers, "Content-Type": "text/markdown"},
                    ).status_code == 204
                    completion = client.post(
                        f"/api/v1/uploads/{upload_id}/complete", json={"checksum": checksum},
                        headers={**headers, "Idempotency-Key": "resume-upload-complete"},
                    )
                    assert completion.status_code == 202, completion.text
                deadline = time.monotonic() + 15
                while True:
                    page = client.get("/api/v1/notifications")
                    assert page.status_code == 200, page.text
                    if page.json()["items"]:
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("原等待通知未创建")
                    time.sleep(0.1)
                if environment.get("SENLY_L04_EXPORT_BROWSER") == "1":
                    control = "/__simulation/control"
                    for _ in range(8):
                        source = client.post(
                            control, json={"operation": "new_run"}, headers=headers,
                        )
                        assert source.status_code == 200, source.text
                        pending = client.post(
                            control, json={"operation": "create_human_wait"}, headers=headers,
                        )
                        assert pending.status_code == 200, pending.text
                        assert pending.json()["run_id"] == source.json()["run_id"]
                        grant = client.post(control, json={
                            "operation": "grant_notification_worker_run",
                            "text": source.json()["run_id"],
                        }, headers=headers)
                        assert grant.status_code == 200, grant.text
                    select_notification_scope(client, state, headers, "notification-export-scope")
                    deadline = time.monotonic() + 35
                    while time.monotonic() < deadline:
                        page = client.get("/api/v1/notifications")
                        assert page.status_code == 200, page.text
                        if len(page.json()["items"]) == 9:
                            break
                        time.sleep(0.1)
                    else:
                        pytest.fail("通知导出分页所需的九条通知尚未生成")
                    browser_environment = {
                        **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                    }
                    download_started = output / "notification-export-download-started"
                    source_revoked = output / "notification-export-source-revoked.json"
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        browser = executor.submit(record_command, root, tmp_path,
                            "notification-export-browser", (
                                "node", "--test", "tests/web/notification-export-real.check.mjs",
                            ), browser_environment,
                        )
                        deadline = time.monotonic() + 110
                        while not download_started.exists() and not browser.done():
                            if time.monotonic() >= deadline:
                                raise TimeoutError("L04 未发送需要复验来源的下载请求")
                            time.sleep(0.05)
                        if download_started.exists():
                            revoke_notification_run_read(admin_url, state, run_id)
                            write_json_once(source_revoked, {
                                "committed_at": datetime.now(UTC).isoformat(),
                            })
                        require_success(browser.result())
                    assert source_revoked.is_file()
                    return
                if environment.get("SENLY_L04_NOTIFICATION_EXPORT") == "1":
                    original_items = page.json()["items"]
                    body = {
                        "filters": {"read_state": "UNREAD"}, "purpose": state["purpose"],
                        "expected_scope_version": selected_scope["scope_version"],
                    }
                    route = "/api/v1/notifications/export"
                    request_key = "SIMULATED-L04-export"
                    command_headers = {**headers, "Idempotency-Key": request_key}
                    created = client.post(route, json=body, headers=command_headers)
                    assert created.status_code == 202, created.text
                    admission = created.json()
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        original = client.get(route, params={"request_key": request_key})
                        assert original.status_code == 200, original.text
                        receipt = original.json()
                        if receipt["state"] == "Ready":
                            break
                        assert receipt["state"] == "Pending", receipt
                        time.sleep(0.1)
                    else:
                        pytest.fail("通知导出原作业没有完成")
                    export_url = f"{route}/{admission['export_id']}"
                    content = client.get(export_url + "/content")
                    assert content.status_code == 200, content.text
                    assert content.headers["Cache-Control"] == "no-store"
                    result = content.json()
                    assert result["run_id"] == admission["run_id"] == receipt["run_id"]
                    assert result["job_id"] == admission["job_id"] == receipt["job_id"]
                    assert result["snapshot_id"] == admission["scope_snapshot_ref"]
                    assert [item["document"] for item in result["items"]] == original_items
                    duplicate = client.post(route, json=body, headers=command_headers)
                    assert duplicate.status_code == 202 and duplicate.json() == receipt
                    changed = client.post(route, json={**body, "filters": {}},
                                          headers=command_headers)
                    assert changed.status_code == 409, changed.text
                    process.kill()
                    process.wait(timeout=30)
                    process = subprocess.Popen(
                        (*command, "--resume"), cwd=root, env=environment,
                        stdout=log, stderr=subprocess.STDOUT, text=True,
                    )
                    wait_ready()
                    with httpx.Client(
                        base_url=client.base_url, cookies=cookies, trust_env=False, timeout=20,
                    ) as resumed:
                        original = resumed.get(route, params={"request_key": request_key})
                        assert original.status_code == 200 and original.json() == receipt
                        content = resumed.get(export_url + "/content")
                        assert content.status_code == 200 and content.json() == result
                        current_scope = select_notification_scope(
                            resumed, state, headers, "new-export-scope",
                        )
                        assert resumed.get(export_url + "/content").status_code == 403
                        current_export = resumed.post(route, json={
                            **body, "expected_scope_version": current_scope["scope_version"],
                        }, headers={**headers, "Idempotency-Key": "SIMULATED-L04-after-scope"})
                        assert current_export.status_code == 202, current_export.text
                        current_url = f"{route}/{current_export.json()['export_id']}"
                        assert resumed.get(current_url).status_code == 200
                        revoke_notification_run_read(admin_url, state, run_id)
                        denied = resumed.get(current_url + "/content")
                        assert denied.status_code == 403, denied.text
                        assert denied.json()["code"] == "NOTIFICATION_EXPORT_SOURCE_DENIED"
                    return
                if all_day:
                    with connect_sse(client, "GET", "/api/v1/notifications/stream"):
                        time.sleep(2)
                        engine = create_engine(admin_url, hide_parameters=True)
                        try:
                            with engine.begin() as connection:
                                connection.execute(
                                    text("SELECT set_config('senly.environment_id',:environment,true),"
                                         "set_config('senly.organization_id',:organization,true)"),
                                    {"environment": state["environment_id"],
                                     "organization": state["organization_id"]},
                                )
                                message_id = page.json()["items"][0]["resource_id"]
                                row = connection.execute(
                                    text("SELECT delivery_status,send_after FROM "
                                         "personal.notification_message WHERE notification_id=:id"),
                                    {"id": message_id},
                                ).one()
                                assert row.delivery_status == "Deferred" and row.send_after is None
                                assert connection.scalar(
                                    text("SELECT count(*) FROM personal.notification_delivery_attempt "
                                         "WHERE notification_id=:id"), {"id": message_id},
                                ) == 0
                        finally:
                            engine.dispose()
                    return
                if revoke_policy:
                    engine = create_engine(admin_url, hide_parameters=True)
                    try:
                        with engine.begin() as connection:
                            connection.execute(
                                text("SELECT set_config('senly.environment_id',:environment,true),"
                                     "set_config('senly.organization_id',:organization,true)"),
                                {"environment": state["environment_id"],
                                 "organization": state["organization_id"]},
                            )
                            message_id = page.json()["items"][0]["resource_id"]
                            send_after = connection.scalar(
                                text("SELECT send_after FROM personal.notification_message "
                                     "WHERE notification_id=:id"), {"id": message_id},
                            )
                            assert send_after is not None and send_after > datetime.now(UTC)
                            policy_id = policies["references"]["allowed_event_policy_ref"]
                            connection.execute(
                                text("SELECT personal.lock_notification_policy_exclusive("
                                     "CAST(:environment AS uuid),CAST(:organization AS uuid),"
                                     "CAST(:policy AS uuid))"),
                                {"environment": state["environment_id"],
                                 "organization": state["organization_id"], "policy": policy_id},
                            )
                            connection.execute(
                                text("UPDATE personal.notification_policy SET revoked_at=now() "
                                     "WHERE policy_id=:policy"), {"policy": policy_id},
                            )
                        with connect_sse(client, "GET", "/api/v1/notifications/stream"):
                            while datetime.now(UTC) <= send_after + timedelta(seconds=2):
                                time.sleep(0.25)
                            with engine.begin() as connection:
                                connection.execute(
                                    text("SELECT set_config('senly.environment_id',:environment,true),"
                                         "set_config('senly.organization_id',:organization,true)"),
                                    {"environment": state["environment_id"],
                                     "organization": state["organization_id"]},
                                )
                                assert connection.scalar(
                                    text("SELECT count(*) FROM personal.notification_delivery_attempt "
                                         "WHERE notification_id=:id"), {"id": message_id},
                                ) == 0
                        assert client.get("/api/v1/session").status_code == 200
                    finally:
                        engine.dispose()
                    return
                assert client.post(
                    "/__simulation/control",
                    json={"operation": "set_delivery_lease_seconds", "count": 1}, headers=headers,
                ).status_code == 200
                assert client.post(
                    "/__simulation/control", json={"operation": "pause_delivery_sent"}, headers=headers
                ).status_code == 200
                assert client.post(
                    "/__simulation/control",
                    json={"operation": "pause_delivery_reconciliation"}, headers=headers,
                ).status_code == 200
                with connect_sse(client, "GET", "/api/v1/notifications/stream") as stream:
                    if deferred:
                        with ThreadPoolExecutor(max_workers=1) as receiver:
                            pending = receiver.submit(lambda: next(stream.iter_sse()))
                            engine = create_engine(admin_url, hide_parameters=True)
                            try:
                                with engine.begin() as connection:
                                    connection.execute(
                                        text("SELECT set_config('senly.environment_id',:environment,true),"
                                             "set_config('senly.organization_id',:organization,true)"),
                                        {"environment": state["environment_id"],
                                         "organization": state["organization_id"]},
                                    )
                                    row = connection.execute(
                                        text("SELECT delivery_status,send_after FROM "
                                             "personal.notification_message WHERE notification_id=:id"),
                                        {"id": page.json()["items"][0]["resource_id"]},
                                    ).one()
                                    assert row.delivery_status == "Deferred"
                                    assert row.send_after > datetime.now(UTC)
                                    assert connection.scalar(
                                        text("SELECT count(*) FROM personal.notification_delivery_attempt "
                                             "WHERE notification_id=:id"),
                                        {"id": page.json()["items"][0]["resource_id"]},
                                    ) == 0
                                    assert not pending.done()
                            finally:
                                engine.dispose()
                            event = pending.result(timeout=150).json()
                    else:
                        event = next(stream.iter_sse()).json()
                    receipt = client.post(
                        f"/api/v1/notifications/{event['notification_id']}/delivery-receipts",
                        json={"attempt_id": event["attempt_id"],
                              "displayed_revision": event["displayed_revision"],
                              "source_request_ref": event["source_request_ref"]},
                        headers={**headers, "Idempotency-Key": "resume-delivery"}, timeout=8,
                    )
                    assert receipt.status_code == 409, receipt.text
                    attempt_url = (
                        f"/api/v1/notifications/{event['notification_id']}/"
                        f"delivery-attempts/{event['attempt_id']}"
                    )
                before = client.get("/api/v1/session")
                snapshot = client.get(f"/api/v1/runs/{state['run_id']}/snapshot")
                assert snapshot.status_code == 200, snapshot.text
                original_cursor = snapshot.json()["run"]["cursor"]
            counts = runtime_object_counts(admin_url, state)
            engine = create_engine(admin_url, hide_parameters=True)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text("SELECT set_config('senly.environment_id',:environment,true),"
                             "set_config('senly.organization_id',:organization,true)"),
                        {"environment": state["environment_id"],
                         "organization": state["organization_id"]},
                    )
                    original_job = connection.execute(
                        text("SELECT a.delivery_job_id,j.status "
                             "FROM personal.notification_delivery_attempt a "
                             "JOIN runtime.job j ON j.environment_id=a.environment_id "
                             "AND j.organization_id=a.organization_id "
                             "AND j.job_id=a.delivery_job_id WHERE a.attempt_id=:attempt"),
                        {"attempt": event["attempt_id"]},
                    ).one()
                    sources = connection.execute(text("""
                        SELECT m.event_id,c.input AS consumption_input,d.input AS delivery_input
                        FROM personal.notification_delivery_attempt a
                        JOIN personal.notification_message m
                          USING(environment_id,organization_id,notification_id)
                        JOIN personal.notification_consumption n ON
                            (n.environment_id,n.organization_id,n.event_id,n.receiver_id,
                             n.source_kind,n.source_resource_id,n.source_version)
                            =(m.environment_id,m.organization_id,m.event_id,m.receiver_id,
                              m.source_kind,m.source_resource_id,m.source_version)
                        JOIN runtime.run c ON (c.environment_id,c.organization_id,c.run_id)
                            =(n.environment_id,n.organization_id,n.run_id)
                        JOIN runtime.run d ON (d.environment_id,d.organization_id,d.run_id)
                            =(a.environment_id,a.organization_id,a.delivery_run_id)
                        WHERE a.attempt_id=:attempt
                    """), {"attempt": event["attempt_id"]}).one()
                    assert sources.consumption_input["variables"]["event_id"] == str(sources.event_id)
                    assert sources.delivery_input["variables"]["notification_id"] == str(
                        event["notification_id"],
                    )
                    assert sources.consumption_input.get("source_event_id") is None
                    assert sources.delivery_input.get("source_event_id") is None
            finally:
                engine.dispose()
            process.kill()
            process.wait(timeout=30)
            checkpoint_path = output / "private" / "composition-checkpoint.json"
            checkpoint = json.loads(read_private(checkpoint_path))
            original_cursor_keys = checkpoint["cursor_keys"]
            legacy_layout = not with_content and not deferred and not all_day
            if legacy_layout:
                checkpoint["cursor_keys"] = [
                    original_cursor_keys[name] for name in LEGACY_CURSOR_ORDER[:-1]
                ]
                write_private(checkpoint_path, json.dumps(checkpoint).encode())
            invalid_resume = subprocess.run(
                (*command, "--resume", "--policy-validity-seconds", "3600"),
                cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT,
                timeout=180, check=False,
            )
            assert invalid_resume.returncode != 0
            log.flush()
            assert "恢复参数与原SIMULATED组合不一致" in (tmp_path / "service.log").read_text()
            process = subprocess.Popen(
                (*command, "--resume"), cwd=root, env=environment,
                stdout=log, stderr=subprocess.STDOUT, text=True,
            )
            wait_ready()
            restored_keys = json.loads(read_private(checkpoint_path))["cursor_keys"]
            if not isinstance(restored_keys, dict):
                raise AssertionError("已恢复的游标密钥必须按消费服务保存")
            assert set(restored_keys) == set(CursorConsumer)
            assert all(
                restored_keys[name] == original_cursor_keys[name]
                for name in (LEGACY_CURSOR_ORDER[:-1] if legacy_layout else LEGACY_CURSOR_ORDER)
            )
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as login_client:
                completed_login = login_client.get(
                    callback.path, params=callback.params, headers={"Cookie": binding},
                    follow_redirects=False,
                )
                assert completed_login.status_code == 303
                repeated_login = login_client.get(
                    callback.path, params=callback.params, headers={"Cookie": binding},
                    follow_redirects=False,
                )
                assert repeated_login.status_code == 401
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", cookies=cookies, trust_env=False
            ) as client:
                after = client.get("/api/v1/session")
                assert after.status_code == 200
                assert after.json()["principal"] == before.json()["principal"]
                assert after.json()["current_scope"] == before.json()["current_scope"]
                validated_cursor = client.get(
                    f"/api/v1/runs/{state['run_id']}/events/cursor",
                    params={"cursor": original_cursor},
                )
                assert validated_cursor.status_code == 204, validated_cursor.text
                assert client.get(f"/api/v1/models/export/{model_export_id}").json()["state"] == "Ready"
                if with_content:
                    repeated = client.post(
                        f"/api/v1/uploads/{upload_id}/complete", json={"checksum": checksum},
                        headers={**headers, "Idempotency-Key": "resume-upload-complete"},
                    )
                    assert repeated.status_code == 202, repeated.text
                    assert repeated.json() == completion.json()
                    object_files = (output / "private/objects").rglob("*")
                    assert any(
                        item.is_file() and hashlib.sha256(item.read_bytes()).hexdigest() == checksum
                        for item in object_files
                    )
                deadline = time.monotonic() + 15
                while True:
                    attempt = client.get(attempt_url)
                    assert attempt.status_code == 200, attempt.text
                    if attempt.json()["status"] == "Delivered":
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("原确认没有在恢复后自动收敛")
                    time.sleep(0.1)
                engine = create_engine(admin_url, hide_parameters=True)
                try:
                    with engine.begin() as connection:
                        connection.execute(
                            text("SELECT set_config('senly.environment_id',:environment,true),"
                                 "set_config('senly.organization_id',:organization,true)"),
                            {"environment": state["environment_id"],
                             "organization": state["organization_id"]},
                        )
                        original = connection.execute(
                            text("SELECT m.sent_at,a.delivery_job_id,j.status "
                                 "FROM personal.notification_message m "
                                 "JOIN personal.notification_delivery_attempt a "
                                 "ON a.environment_id=m.environment_id "
                                 "AND a.organization_id=m.organization_id "
                                 "AND a.notification_id=m.notification_id "
                                 "JOIN runtime.job j ON j.environment_id=a.environment_id "
                                 "AND j.organization_id=a.organization_id "
                                 "AND j.job_id=a.delivery_job_id "
                                 "WHERE a.attempt_id=:attempt"),
                            {"attempt": event["attempt_id"]},
                        ).one()
                        assert original.sent_at is None
                        assert original.delivery_job_id == original_job.delivery_job_id
                        assert original.status == original_job.status
                        assert connection.scalar(
                            text("SELECT count(*) FROM personal.notification_delivery_attempt "
                                 "WHERE notification_id=:notification"),
                            {"notification": event["notification_id"]},
                        ) == 1
                finally:
                    engine.dispose()
                assert client.get(result_url).status_code == 200
                revoked = client.post(
                    "/__simulation/control",
                    json={"operation": "revoke_model_read", "text": state["model_id"]},
                    headers=headers,
                )
                assert revoked.status_code == 200, revoked.text
                select_notification_scope(client, state, headers, "resume-model-revoked-scope")
                assert client.get(
                    f"/api/v1/runs/{model_export.json()['run_id']}"
                ).status_code == 403
                assert client.get(result_url).status_code == 403
            assert runtime_object_counts(admin_url, state) == counts
            assert json.loads((output / "joint-state.json").read_text()) == state
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=30)
        database.stop()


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
                export_role = connection.execute(
                    text(
                        "SELECT rolsuper,rolbypassrls FROM pg_roles "
                        "WHERE rolname='senly_identity_export'"
                    )
                ).one()
                assert not any(export_role)
                assert connection.scalar(
                    text(
                        "SELECT has_table_privilege('senly_fr12_identity',"
                        "'identity.membership','SELECT,INSERT,UPDATE,DELETE')"
                    )
                )
                assert not connection.scalar(
                    text("SELECT has_table_privilege('senly_fr12_identity','runtime.run','SELECT')")
                )
                for table in (
                    "tooling.access_grant_revision", "tooling.access_grant_command",
                    "tooling.access_grant_consumer_receipt",
                    "tooling.access_grant_verification_request",
                    "tooling.access_grant_verification", "tooling.access_grant_event",
                    "tooling.access_grant_decision",
                ):
                    for permission in ("SELECT", "INSERT"):
                        assert connection.scalar(
                            text("SELECT has_table_privilege('senly_tooling',:table,:permission)"),
                            {"table": table, "permission": permission},
                        )
                    for permission in ("UPDATE", "DELETE"):
                        assert not connection.scalar(
                            text("SELECT has_table_privilege('senly_tooling',:table,:permission)"),
                            {"table": table, "permission": permission},
                        )
                for permission in ("SELECT", "INSERT"):
                    assert connection.scalar(
                        text("SELECT has_table_privilege('senly_tooling','runtime.outbox',:permission)"),
                        {"permission": permission},
                    )
                    for table in (
                        "model_gateway.verification_execution", "model_gateway.verification_authority",
                    ):
                        assert connection.scalar(
                            text("SELECT has_table_privilege('senly_fr07_gateway',:table,:permission)"),
                            {"table": table, "permission": permission},
                        )
                for permission in ("UPDATE", "DELETE"):
                    for table in (
                        "model_gateway.verification_execution", "model_gateway.verification_authority",
                    ):
                        assert not connection.scalar(
                            text("SELECT has_table_privilege('senly_fr07_gateway',:table,:permission)"),
                            {"table": table, "permission": permission},
                        )
                    assert not connection.scalar(
                        text("SELECT has_table_privilege('senly_context',"
                             "'context.data_processing_policy',:permission)"),
                        {"permission": permission},
                    )
                for permission in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    assert not connection.scalar(
                        text("SELECT has_table_privilege('senly_c03_runtime',"
                             "'model_gateway.verification_authority',:permission)"),
                        {"permission": permission},
                    )
                for column in ("verification_id", "run_id", "model_id", "profile_ref", "input_ref"):
                    assert connection.scalar(
                        text("SELECT has_column_privilege('senly_c03_runtime',"
                             "'model_gateway.verification_authority',:column,'SELECT')"),
                        {"column": column},
                    )
                for column in ("authenticated_identity", "execution_context", "session_scope",
                               "request_hash", "authority_hash"):
                    assert not connection.scalar(
                        text("SELECT has_column_privilege('senly_c03_runtime',"
                             "'model_gateway.verification_authority',:column,'SELECT')"),
                        {"column": column},
                    )
                assert connection.scalar(text(
                    "SELECT has_function_privilege('senly_fr07_gateway',"
                    "'context.lock_data_processing_policy(uuid,uuid,boolean)','EXECUTE')"
                ))
                assert connection.scalar(text(
                    "SELECT has_function_privilege('senly_fr07_reconcile',"
                    "'model_gateway.reconcile_cancelled_verification(uuid,uuid,uuid,uuid,uuid)',"
                    "'EXECUTE')"
                ))
                for table in ("runtime.run", "model_gateway.model_resource",
                              "model_gateway.verification"):
                    assert not connection.scalar(
                        text("SELECT has_table_privilege('senly_fr07_reconcile',:table,'UPDATE')"),
                        {"table": table},
                    )
                    assert not connection.scalar(
                        text("SELECT has_any_column_privilege('senly_fr07_reconcile',:table,'UPDATE')"),
                        {"table": table},
                    )
                assert not connection.scalar(text(
                    "SELECT has_column_privilege('senly_fr07_reconcile',"
                    "'model_gateway.verification_authority','authenticated_identity','SELECT')"
                ))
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
        docx_executable, font_manifest = _resolve_office_render_assets(root, environment)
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
            "--upload-docx-executable",
            docx_executable,
            "--upload-font-manifest",
            font_manifest,
            "--policy-validity-seconds",
            "28800",
            "--worker-token-lifetime-seconds",
            "30",
        )
        with (tmp_path / "service.log").open("w") as log:
            process = subprocess.Popen(
                command, cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                write_json_once(
                    tmp_path / "service-process.json",
                    {
                        "environment_mode": "SIMULATED",
                        "process_id": process.pid,
                        "started_at": datetime.now(UTC).isoformat(),
                    },
                )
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
                checkpoint_path = private / "composition-checkpoint.json"
                assert checkpoint_path.stat().st_mode & 0o777 == 0o600
                checkpoint = json.loads(checkpoint_path.read_text())
                assert checkpoint["environment_id"] == state["environment_id"]
                assert checkpoint["organization_id"] == state["organization_id"]
                assert checkpoint["current_run"]["run_id"] == state["run_id"]
                assert checkpoint["secondary_principal_id"] == state["secondary_principal_id"]
                cursor_keys = checkpoint["cursor_keys"]
                if not isinstance(cursor_keys, dict):
                    raise AssertionError("组合检查点需要按消费服务登记游标密钥")
                assert set(cursor_keys) == set(CursorConsumer)
                assert json.loads(checkpoint["identity_material"])["schema_version"] == "1"
                assert state["runtime_database_role"] == "senly_c03_runtime"
                assert state["policy_validity_seconds"] == 28800
                policy_engine = create_engine(admin_url, hide_parameters=True)
                try:
                    with policy_engine.connect() as connection:
                        for table in ("identity.membership", "identity.resource_grant"):
                            expiry = connection.scalar(
                                text(
                                    f"SELECT min(valid_until) FROM {table} "
                                    "WHERE environment_id=:environment AND principal_id=:principal"
                                ),
                                {
                                    "environment": state["environment_id"],
                                    "principal": state["principal_id"],
                                },
                            )
                            assert expiry > datetime.now(UTC) + timedelta(hours=7)
                        source_expiry = connection.scalar(
                            text(
                                "SELECT min(valid_until) FROM content.source_policy "
                                "WHERE environment_id=:environment"
                            ),
                            {"environment": state["environment_id"]},
                        )
                        assert source_expiry > datetime.now(UTC) + timedelta(hours=7)
                finally:
                    policy_engine.dispose()
                with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
                    assert client.get("/api/v1/session").status_code == 401
                    assert client.get("/api/v1/models").status_code == 401
                    assert client.get("/api/v1/context-grants").status_code == 401
                    assert client.get("/api/v1/desktop/settings").status_code == 401
                    assert client.get("/api/v1/data/recovery").status_code == 401
                    assert client.get("/api/v1/semantics/metrics").status_code == 401
                    assert client.get("/api/v1/training/courses").status_code == 401
                    assert client.get("/api/v1/objects").status_code == 401
                    assert client.get("/api/v1/support/tickets").status_code == 401
                    assert client.get("/api/v1/acceptances").status_code == 401
                    assert client.get("/api/v1/pharmacy/tasks").status_code == 401
                    assert client.get("/api/v1/suppliers/profiles").status_code == 401
                    assert client.get("/api/v1/adoption").status_code == 401
                    assert client.get("/api/v1/tooling/tools").status_code == 401
                    login = client.get("/api/v1/auth/login", follow_redirects=False)
                    assert login.status_code == 302
                    authorization = httpx.URL(login.headers["location"])
                    assert authorization.scheme == "https"
                    assert authorization.host == "localhost" and authorization.port == 15178
                    assert authorization.path == "/__simulation/authorize"
                    for invalid in (
                        {"client_id": "SIMULATED-unregistered-client"},
                        {"redirect_uri": "https://localhost:15178/unregistered-callback"},
                        {"scope": "profile"},
                    ):
                        query = dict(authorization.params)
                        query.update(invalid)
                        denied_authorization = client.get(
                            authorization.path, params=query, follow_redirects=False
                        )
                        assert denied_authorization.status_code == 400
                        assert "location" not in denied_authorization.headers
                    for resource in ("cases", "work-items", "handoffs"):
                        assert client.get(f"/api/v1/{resource}/{uuid4()}").status_code == 401
                        assert client.get("/api/v1/" + resource).status_code == 401
                    receipt_path = f"/api/v1/work-items/{uuid4()}/accept"
                    receipt_headers = {
                        "Idempotency-Key": "SIMULATED-composition-receipt-denied",
                        "If-Match": '"1"',
                    }
                    receipt_input: dict[str, object] = {
                        "reason": "SIMULATED组合接收权限检查",
                        "result_refs": [],
                    }
                    assert (
                        client.post(
                            receipt_path, json=receipt_input, headers=receipt_headers
                        ).status_code
                        == 401
                    )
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
                    new_run = client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    )
                    assert new_run.status_code == 200
                    waiting = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert waiting.status_code == 200, waiting.text
                    worker_run = client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_worker_run",
                              "text": waiting.json()["run_id"]}, headers=headers,
                    )
                    assert worker_run.status_code == 200, worker_run.text
                    withdrawn = client.post(
                        "/__simulation/control",
                        json={"operation": "revoke_notification_source",
                              "text": waiting.json()["run_id"]}, headers=headers,
                    )
                    assert withdrawn.status_code == 200, withdrawn.text
                    time.sleep(1)
                    before_settings = client.get("/api/v1/notifications")
                    assert before_settings.status_code == 200, before_settings.text
                    assert before_settings.json()["items"] == []
                    notification_policies = json.loads(
                        (output / "notification-policies.json").read_text()
                    )
                    settings_input = {
                        "kind": "NOTIFICATION_SETTINGS",
                        "definition": {
                            "enabled_event_types": ["HUMAN_REQUIRED"],
                            "channels": ["WORKBENCH"],
                            "quiet_hours": {
                                "enabled": False,
                                "start": "22:00",
                                "end": "07:00",
                                "timezone": "Asia/Shanghai",
                            },
                            "hide_body_when_locked": True,
                            "public_device_presence_only": True,
                            **notification_policies["references"],
                        },
                    }
                    settings_headers = {
                        **headers,
                        "Idempotency-Key": "SIMULATED-notification-settings",
                    }
                    saved_settings = client.post(
                        "/api/v1/notifications", json=settings_input, headers=settings_headers
                    )
                    assert saved_settings.status_code == 201, saved_settings.text
                    repeated_settings = client.post(
                        "/api/v1/notifications", json=settings_input, headers=settings_headers
                    )
                    assert repeated_settings.json() == saved_settings.json()
                    settings_grant = client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_settings",
                              "text": saved_settings.json()["resource_id"]},
                        headers=headers,
                    )
                    assert settings_grant.status_code == 200
                    settings_page = client.get(
                        "/api/v1/notifications", params={"kind": "NOTIFICATION_SETTINGS"}
                    )
                    assert settings_page.status_code == 200, settings_page.text
                    assert settings_page.json()["items"][0] == saved_settings.json()
                    time.sleep(1)
                    no_recipient_access = client.get("/api/v1/notifications")
                    assert no_recipient_access.status_code == 200, no_recipient_access.text
                    assert no_recipient_access.json()["items"] == []
                    restored = client.post(
                        "/__simulation/control",
                        json={"operation": "restore_notification_source",
                              "text": waiting.json()["run_id"]}, headers=headers,
                    )
                    assert restored.status_code == 200, restored.text
                    deadline = time.monotonic() + 15
                    while True:
                        page = client.get("/api/v1/notifications")
                        assert page.status_code == 200, page.text
                        if page.json()["items"]:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("通知消费服务未创建等待消息")
                        time.sleep(0.1)
                    repeated_schedule = client.post(
                        "/__simulation/control",
                        json={"operation": "schedule_notification"}, headers=headers,
                    )
                    assert repeated_schedule.status_code == 200, repeated_schedule.text
                    assert repeated_schedule.json() == {"discovered": 0, "processed": 0}
                    consume = {"operation": "consume_wait", "text": waiting.json()["event_id"]}
                    message = client.post("/__simulation/control", json=consume, headers=headers)
                    assert message.status_code == 200, message.text
                    replay = client.post("/__simulation/control", json=consume, headers=headers)
                    assert replay.status_code == 200 and replay.json() == message.json()
                    notifications = client.get("/api/v1/notifications")
                    assert notifications.status_code == 200, notifications.text
                    (notification,) = notifications.json()["items"]
                    assert notification["resource_id"] == message.json()["notification_id"]
                    assert notification["source_resource_id"] == waiting.json()["wait_id"]
                    assert notification["read_state"] == "UNREAD"
                    assert notification["delivery_status"] == "Pending"
                    assert notifications.json()["total_count"] == "1"
                    unread = client.get(
                        "/api/v1/notifications", params={"read_state": "UNREAD", "search": "人工"}
                    )
                    assert unread.status_code == 200 and unread.json()["total_count"] == "1"
                    notification_id = notification["resource_id"]
                    assert client.get(f"/api/v1/notifications/{uuid4()}/receipts").status_code == 404
                    assert client.post(
                        "/__simulation/control", json={"operation": "switch_secondary"}, headers=headers
                    ).status_code == 200
                    secondary_session = json.loads(session_path.read_text())
                    client.cookies.update(
                        {item["name"]: item["value"] for item in secondary_session["cookies"]}
                    )
                    headers["X-CSRF-Token"] = next(
                        item["value"] for item in secondary_session["cookies"]
                        if item["name"] == "senly_csrf"
                    )
                    receipt_url = f"/api/v1/notifications/{notification_id}/receipts"
                    assert client.get(receipt_url).status_code == 403
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "grant_secondary_notification_actions"}, headers=headers,
                    ).status_code == 200
                    assert client.get(receipt_url).status_code == 404
                    assert client.post(
                        f"/api/v1/notifications/{notification_id}/acknowledge",
                        json={"version": "1", "source_ref": notification["event_id"],
                              "reason": "SIMULATED接收人范围检查", "displayed_revision": "1"},
                        headers={**headers, "Idempotency-Key": "SIMULATED-other-receiver",
                                 "If-Match": '"1"'},
                    ).status_code == 404
                    assert client.post(
                        "/__simulation/control", json={"operation": "switch_primary"}, headers=headers
                    ).status_code == 200
                    session = json.loads(session_path.read_text())
                    client.cookies.update({item["name"]: item["value"] for item in session["cookies"]})
                    headers["X-CSRF-Token"] = next(
                        item["value"] for item in session["cookies"] if item["name"] == "senly_csrf"
                    )
                    notification_receipt_input = {
                        "version": notification["version"],
                        "source_ref": notification["event_id"],
                        "reason": "SIMULATED本人阅读通知",
                        "displayed_revision": notification["revision"],
                    }
                    notification_receipt_headers = {
                        **headers, "Idempotency-Key": "SIMULATED-notification-read",
                        "If-Match": '"' + notification["version"] + '"',
                    }
                    receipt = client.post(
                        f"/api/v1/notifications/{notification_id}/acknowledge",
                        json=notification_receipt_input, headers=notification_receipt_headers,
                    )
                    assert receipt.status_code == 200, receipt.text
                    assert receipt.json()["read_state"] == "READ"
                    assert receipt.json()["delivery_status"] == "Pending"
                    repeated_receipt = client.post(
                        f"/api/v1/notifications/{notification_id}/acknowledge",
                        json=notification_receipt_input, headers=notification_receipt_headers,
                    )
                    assert repeated_receipt.status_code == 200
                    assert repeated_receipt.json() == receipt.json()
                    stale_receipt = client.post(
                        f"/api/v1/notifications/{notification_id}/acknowledge",
                        json=notification_receipt_input,
                        headers={
                            **notification_receipt_headers,
                            "Idempotency-Key": "SIMULATED-notification-stale",
                        },
                    )
                    assert stale_receipt.status_code == 409
                    receipt_page = client.get(f"/api/v1/notifications/{notification_id}/receipts")
                    assert receipt_page.status_code == 200, receipt_page.text
                    (stored_receipt,) = receipt_page.json()["items"]
                    assert stored_receipt["kind"] == "READ"
                    assert stored_receipt["notification_id"] == notification_id
                    assert stored_receipt["read_by"] == state["principal_id"]
                    read_list = client.get("/api/v1/notifications", params={"read_state": "READ"})
                    assert read_list.status_code == 200 and read_list.json()["total_count"] == "1"
                    revoked_source = client.post(
                        "/__simulation/control",
                        json={
                            "operation": "revoke_notification_source",
                            "text": waiting.json()["run_id"],
                        },
                        headers=headers,
                    )
                    assert revoked_source.status_code == 200
                    hidden = client.get("/api/v1/notifications")
                    assert hidden.status_code == 200 and hidden.json()["total_count"] == "0"
                    assert client.post(
                        f"/api/v1/notifications/{notification_id}/acknowledge",
                        json=notification_receipt_input, headers=notification_receipt_headers,
                    ).status_code == 403
                    case = client.post(
                        "/api/v1/cases",
                        json={
                            "mode": "finance_discrepancy", "title": "SIMULATED通知事项",
                            "business_key": "SIMULATED-notification-" + uuid4().hex,
                            "owner_id": state["principal_id"], "priority": "High",
                            "deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                            "receiver_role": "SIMULATED财务岗位",
                            "source_refs": ["urn:senly:simulation:case-source:1"],
                            "profile": finance_profile(),
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-notification-case"},
                    )
                    assert case.status_code == 201, case.text
                    case_id = case.json()["case_id"]
                    case_grant = client.post(
                        "/__simulation/control",
                        json={"operation": "grant_case_read", "text": case_id}, headers=headers,
                    )
                    assert case_grant.status_code == 200, case_grant.text
                    scope_session = client.get("/api/v1/session").json()
                    scope_membership = scope_session["memberships"][0]
                    selected_scope = client.post(
                        "/api/v1/session/scope",
                        json={
                            "environment_id": state["environment_id"],
                            "organization_id": state["organization_id"],
                            "membership_id": scope_membership["membership_id"],
                            "position_id": scope_membership["position_id"],
                            "purpose": state["purpose"],
                            "policy_version": scope_session["policy_version"],
                            "expected_scope_version": (
                                None if scope_session["current_scope"] is None
                                else scope_session["current_scope"]["scope_version"]
                            ),
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-notification-scope"},
                    )
                    assert selected_scope.status_code == 200, selected_scope.text
                    handoff = client.post(
                        "/api/v1/handoffs",
                        json={
                            "case_id": case_id, "receiver_id": state["principal_id"],
                            "receiver_role": "SIMULATED财务岗位", "scope_ref": state["organization_id"],
                            "deadline_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                            "reason": "SIMULATED交接通知", "result_refs": ["urn:senly:simulation:case:1"],
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-notification-handoff"},
                    )
                    assert handoff.status_code == 201, handoff.text
                    worker_case = client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_worker_case", "text": case_id},
                        headers=headers,
                    )
                    assert worker_case.status_code == 200, worker_case.text
                    deadline = time.monotonic() + 15
                    while True:
                        case_notifications = client.get("/api/v1/notifications")
                        assert case_notifications.status_code == 200, case_notifications.text
                        if case_notifications.json()["items"]:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("通知消费服务未创建事项消息")
                        time.sleep(0.1)
                    consume_case = {
                        "operation": "consume_handoff", "text": handoff.json()["handoff_id"]
                    }
                    case_message = client.post(
                        "/__simulation/control", json=consume_case, headers=headers
                    )
                    assert case_message.status_code == 200, case_message.text
                    repeated_case = client.post(
                        "/__simulation/control", json=consume_case, headers=headers
                    )
                    assert repeated_case.json() == case_message.json()
                    case_notifications = client.get("/api/v1/notifications")
                    assert case_notifications.status_code == 200, case_notifications.text
                    (case_notification,) = case_notifications.json()["items"]
                    assert case_notification["source_kind"] == "CASE"
                    assert case_notification["source_resource_id"] == case_id
                    assert case_notification["source_run_id"] is None
                    case_notification_id = case_notification["resource_id"]
                    case_receipt = client.post(
                        f"/api/v1/notifications/{case_notification_id}/acknowledge",
                        json={
                            "version": case_notification["version"],
                            "source_ref": case_notification["event_id"],
                            "reason": "SIMULATED本人阅读交接通知",
                            "displayed_revision": case_notification["revision"],
                        },
                        headers={
                            **headers, "Idempotency-Key": "SIMULATED-case-notification-read",
                            "If-Match": '"' + case_notification["version"] + '"',
                        },
                    )
                    assert case_receipt.status_code == 200, case_receipt.text
                    after_notification = client.get("/api/v1/session").json()
                    assert after_notification["policy_version"] == scope_session["policy_version"]
                    assert after_notification["current_scope"] == selected_scope.json()["current_scope"]
                    assert case_receipt.json()["read_state"] == "READ"
                    case_receipts = client.get(
                        f"/api/v1/notifications/{case_notification_id}/receipts"
                    )
                    assert case_receipts.status_code == 200
                    assert case_receipts.json()["items"][0]["kind"] == "READ"
                    assert client.post(
                        "/__simulation/control", json={"operation": "pause_delivery_sent"}, headers=headers
                    ).status_code == 200
                    with connect_sse(client, "GET", "/api/v1/notifications/stream") as stream:
                        delivery = next(stream.iter_sse())
                        assert delivery.event == "notification.delivery"
                        delivery_event = delivery.json()
                        assert delivery_event["notification_id"] == case_notification_id
                        assert delivery_event["receiver_id"] == state["principal_id"]
                        delivery_input = {
                            "attempt_id": delivery_event["attempt_id"],
                            "displayed_revision": delivery_event["displayed_revision"],
                            "source_request_ref": delivery_event["source_request_ref"],
                        }
                        delivery_headers = {
                            **headers, "Idempotency-Key": "SIMULATED-workbench-delivery",
                        }
                        delivery_receipt_url = (
                            f"/api/v1/notifications/{case_notification_id}/delivery-receipts"
                        )
                        with ThreadPoolExecutor(max_workers=1) as executor:
                            pending_receipt = executor.submit(
                                client.post, delivery_receipt_url,
                                json=delivery_input, headers=delivery_headers,
                            )
                            confirmation_engine = create_engine(admin_url, hide_parameters=True)
                            try:
                                deadline = time.monotonic() + 3
                                while True:
                                    with confirmation_engine.begin() as connection:
                                        connection.execute(text(
                                            "SELECT set_config('senly.environment_id',:environment,true),"
                                            "set_config('senly.organization_id',:organization,true)"
                                        ), {"environment": state["environment_id"],
                                            "organization": state["organization_id"]})
                                        recorded = connection.scalar(text(
                                            "SELECT count(*) FROM personal.notification_delivery_confirmation "
                                            "WHERE attempt_id=:attempt"
                                        ), {"attempt": delivery_event["attempt_id"]})
                                    if recorded:
                                        break
                                    if time.monotonic() >= deadline:
                                        raise TimeoutError("送达确认入站记录未保存")
                                    time.sleep(0.05)
                                assert not pending_receipt.done()
                                assert client.post(
                                    "/__simulation/control", json={"operation": "resume_delivery_sent"},
                                    headers=headers,
                                ).status_code == 200
                                delivery_receipt = pending_receipt.result(timeout=5)
                            finally:
                                confirmation_engine.dispose()
                        assert delivery_receipt.status_code == 201, delivery_receipt.text
                        assert delivery_receipt.json()["status"] == "Delivered"
                        repeated_delivery = client.post(
                            delivery_receipt_url, json=delivery_input, headers=delivery_headers,
                        )
                        assert repeated_delivery.status_code == 201
                        assert repeated_delivery.json() == delivery_receipt.json()
                    attempt_url = (
                        f"/api/v1/notifications/{case_notification_id}/delivery-attempts/"
                        + delivery_event["attempt_id"]
                    )
                    attempt = client.get(attempt_url)
                    assert attempt.status_code == 200 and attempt.json()["status"] == "Delivered"
                    both_receipts = client.get(f"/api/v1/notifications/{case_notification_id}/receipts")
                    assert {item["kind"] for item in both_receipts.json()["items"]} == {
                        "READ", "DELIVERY"
                    }
                    time.sleep(0.5)
                    with connect_sse(
                        client, "GET", "/api/v1/notifications/stream", timeout=1,
                        headers={"Last-Event-ID": delivery_event["attempt_id"]},
                    ) as resumed_stream:
                        with pytest.raises(httpx.ReadTimeout):
                            next(resumed_stream.iter_sse())
                    for _ in range(2):
                        assert client.post(
                            "/__simulation/control", json={"operation": "new_run"}, headers=headers
                        ).status_code == 200
                        extra_wait = client.post(
                            "/__simulation/control",
                            json={"operation": "create_human_wait"}, headers=headers,
                        )
                        assert extra_wait.status_code == 200
                        assert client.post(
                            "/__simulation/control",
                            json={"operation": "consume_wait", "text": extra_wait.json()["event_id"]},
                            headers=headers,
                        ).status_code == 200
                    first_page = client.get("/api/v1/notifications", params={"limit": 1})
                    assert first_page.status_code == 200
                    assert first_page.json()["total_count"] == "3"
                    page_cursor = first_page.json()["next_cursor"]
                    assert page_cursor
                    second_page = client.get(
                        "/api/v1/notifications", params={"limit": 1, "cursor": page_cursor}
                    )
                    assert second_page.status_code == 200
                    assert second_page.json()["total_count"] == "3"
                    assert (
                        first_page.json()["items"][0]["resource_id"]
                        != second_page.json()["items"][0]["resource_id"]
                    )
                    assert client.get(
                        "/api/v1/notifications",
                        params={"limit": 1, "cursor": page_cursor, "search": "人工"},
                    ).status_code == 403
                    matching = client.get("/api/v1/notifications", params={"search": "人工"})
                    assert matching.status_code == 200 and matching.json()["total_count"] == "2"
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    uncertain_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert uncertain_wait.status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_worker_run",
                              "text": uncertain_wait.json()["run_id"]}, headers=headers,
                    ).status_code == 200
                    deadline = time.monotonic() + 15
                    while True:
                        page = client.get("/api/v1/notifications")
                        uncertain = [item for item in page.json()["items"]
                                     if item["source_ref"] == uncertain_wait.json()["event_id"]]
                        if uncertain:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("原等待通知未创建")
                        time.sleep(0.1)
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "set_delivery_lease_seconds", "count": 1}, headers=headers,
                    ).status_code == 200
                    select_notification_scope(client, state, headers, "SIMULATED-unknown-scope")
                    assert client.post(
                        "/__simulation/control", json={"operation": "pause_delivery_sent"}, headers=headers
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "pause_delivery_reconciliation"}, headers=headers,
                    ).status_code == 200
                    with connect_sse(client, "GET", "/api/v1/notifications/stream") as stream:
                        unknown_event = next(stream.iter_sse()).json()
                        assert unknown_event["notification_id"] == uncertain[0]["resource_id"]
                        unknown_input = {
                            "attempt_id": unknown_event["attempt_id"],
                            "displayed_revision": unknown_event["displayed_revision"],
                            "source_request_ref": unknown_event["source_request_ref"],
                        }
                        unknown_url = (
                            f"/api/v1/notifications/{unknown_event['notification_id']}/delivery-receipts"
                        )
                        unknown_headers = {**headers, "Idempotency-Key": "SIMULATED-unknown-delivery"}
                        unknown_response = client.post(
                            unknown_url, json=unknown_input, headers=unknown_headers, timeout=8,
                        )
                        assert unknown_response.status_code == 409, unknown_response.text
                        original_attempt_url = (
                            f"/api/v1/notifications/{unknown_event['notification_id']}/"
                            f"delivery-attempts/{unknown_event['attempt_id']}"
                        )
                    assert client.post(
                        "/__simulation/control", json={"operation": "resume_delivery_sent"},
                        headers=headers,
                    ).status_code == 200
                    deadline = time.monotonic() + 5
                    while True:
                        connections = client.post(
                            "/__simulation/control", json={"operation": "delivery_connection_state"},
                            headers=headers,
                        )
                        assert connections.status_code == 200
                        if connections.json()["connection_count"] == 0:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("原通知连接未结束")
                        time.sleep(0.1)
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "resume_delivery_reconciliation"}, headers=headers,
                    ).status_code == 200
                    deadline = time.monotonic() + 5
                    while True:
                        original_attempt = client.get(original_attempt_url)
                        assert original_attempt.status_code == 200, original_attempt.text
                        if original_attempt.json()["status"] == "Delivered":
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("原确认没有自动收敛")
                        time.sleep(0.1)
                    recovered_delivery = client.post(
                        unknown_url, json=unknown_input, headers=unknown_headers,
                    )
                    assert recovered_delivery.status_code == 201, recovered_delivery.text
                    assert recovered_delivery.json()["status"] == "Delivered"
                    after_unknown = client.get("/api/v1/notifications")
                    recovered_message = next(item for item in after_unknown.json()["items"]
                                             if item["resource_id"] == unknown_event["notification_id"])
                    assert recovered_message["delivery_status"] == "Delivered"
                    assert recovered_message["sent_at"] is None
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "set_delivery_lease_seconds", "count": 60}, headers=headers,
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    scope_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert scope_wait.status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_worker_run",
                              "text": scope_wait.json()["run_id"]}, headers=headers,
                    ).status_code == 200
                    deadline = time.monotonic() + 15
                    while True:
                        page = client.get("/api/v1/notifications")
                        scope_messages = [item for item in page.json()["items"]
                                          if item["source_ref"] == scope_wait.json()["event_id"]]
                        if scope_messages:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("范围检查通知未创建")
                        time.sleep(0.1)
                    original_confirmation_scope = select_notification_scope(
                        client, state, headers, "SIMULATED-original-confirmation-scope"
                    )
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "set_delivery_lease_seconds", "count": 1}, headers=headers,
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control", json={"operation": "pause_delivery_sent"}, headers=headers
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "pause_delivery_reconciliation"}, headers=headers,
                    ).status_code == 200
                    time.sleep(0.5)
                    with connect_sse(client, "GET", "/api/v1/notifications/stream") as stream:
                        scope_event = next(stream.iter_sse()).json()
                        assert scope_event["notification_id"] == scope_messages[0]["resource_id"]
                        scope_input = {key: scope_event[key] for key in (
                            "attempt_id", "displayed_revision", "source_request_ref"
                        )}
                        scope_url = (
                            f"/api/v1/notifications/{scope_event['notification_id']}/delivery-receipts"
                        )
                        scope_headers = {**headers, "Idempotency-Key": "SIMULATED-old-scope-confirmation"}
                        scope_response = client.post(
                            scope_url, json=scope_input, headers=scope_headers, timeout=8,
                        )
                        assert scope_response.status_code == 409, scope_response.text
                        changed_confirmation_scope = select_notification_scope(
                            client, state, headers, "SIMULATED-changed-confirmation-scope"
                        )
                        assert changed_confirmation_scope["scope_id"] != original_confirmation_scope["scope_id"]
                    assert client.post(
                        "/__simulation/control", json={"operation": "resume_delivery_sent"}, headers=headers
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "resume_delivery_reconciliation"}, headers=headers,
                    ).status_code == 200
                    time.sleep(1)
                    scope_attempt = client.get(
                        f"/api/v1/notifications/{scope_event['notification_id']}/"
                        f"delivery-attempts/{scope_event['attempt_id']}"
                    )
                    assert scope_attempt.status_code == 200 and scope_attempt.json()["status"] == "Unknown"
                    assert client.post(
                        scope_url, json=scope_input, headers=scope_headers,
                    ).status_code == 404
                    scope_receipts = client.get(
                        f"/api/v1/notifications/{scope_event['notification_id']}/receipts"
                    )
                    assert scope_receipts.status_code == 200 and scope_receipts.json()["items"] == []
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "set_delivery_lease_seconds", "count": 60}, headers=headers,
                    ).status_code == 200
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    session_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert session_wait.status_code == 200
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "grant_notification_worker_run",
                              "text": session_wait.json()["run_id"]}, headers=headers,
                    ).status_code == 200
                    deadline = time.monotonic() + 15
                    while True:
                        page = client.get("/api/v1/notifications")
                        target = [item for item in page.json()["items"]
                                  if item["source_ref"] == session_wait.json()["event_id"]]
                        if target:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError("原会话通知未创建")
                        time.sleep(0.1)
                    assert client.post(
                        "/__simulation/control", json={"operation": "pause_delivery_sent"}, headers=headers
                    ).status_code == 200
                    original_scope = select_notification_scope(
                        client, state, headers, "SIMULATED-session-scope"
                    )
                    time.sleep(0.5)
                    with connect_sse(client, "GET", "/api/v1/notifications/stream") as stream:
                        session_event = next(stream.iter_sse()).json()
                        assert session_event["notification_id"] == target[0]["resource_id"]
                        changed_scope = select_notification_scope(
                            client, state, headers, "SIMULATED-changed-delivery-scope"
                        )
                        assert changed_scope["scope_id"] != original_scope["scope_id"]
                        assert int(str(changed_scope["scope_version"])) > int(
                            str(original_scope["scope_version"])
                        )
                        original_cookies = {item["name"]: item["value"] for item in session["cookies"]}
                        original_csrf = headers["X-CSRF-Token"]
                        session_url = (
                            f"/api/v1/notifications/{session_event['notification_id']}/delivery-receipts"
                        )
                        session_input = {key: session_event[key] for key in (
                            "attempt_id", "displayed_revision", "source_request_ref"
                        )}
                        session_headers = {**headers, "Idempotency-Key": "SIMULATED-session-delivery"}
                        assert client.post(
                            session_url, json=session_input, headers=session_headers
                        ).status_code == 404
                        assert client.post(
                            "/__simulation/control", json={"operation": "switch_primary"}, headers=headers
                        ).status_code == 200
                        session = json.loads(session_path.read_text())
                        client.cookies.update({item["name"]: item["value"] for item in session["cookies"]})
                        headers["X-CSRF-Token"] = next(
                            item["value"] for item in session["cookies"] if item["name"] == "senly_csrf"
                        )
                        select_notification_scope(client, state, headers, "SIMULATED-new-session-scope")
                        session_headers = {**headers, "Idempotency-Key": "SIMULATED-session-delivery"}
                        assert client.post(
                            session_url, json=session_input, headers=session_headers
                        ).status_code == 404
                        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as former_client:
                            former_client.cookies.update(original_cookies)
                            former_headers = {**session_headers, "X-CSRF-Token": original_csrf}
                            assert former_client.post(
                                session_url, json=session_input, headers=former_headers
                            ).status_code in {401, 403}
                        assert client.post(
                            "/__simulation/control", json={"operation": "resume_delivery_sent"},
                            headers=headers,
                        ).status_code == 200
                    session_receipts = client.get(
                        f"/api/v1/notifications/{session_event['notification_id']}/receipts"
                    )
                    assert session_receipts.status_code == 200
                    assert all(item["kind"] != "DELIVERY" for item in session_receipts.json()["items"])
                    next_run = client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    )
                    assert next_run.status_code == 200
                    stale_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert stale_wait.status_code == 200, stale_wait.text
                    leased = client.post(
                        "/__simulation/control",
                        json={"operation": "lease_notification"}, headers=headers,
                    )
                    assert leased.status_code == 200, leased.text
                    time.sleep(1.2)
                    expired = client.post(
                        "/__simulation/control",
                        json={"operation": "mark_notification_unknown"}, headers=headers,
                    )
                    assert expired.status_code == 200 and expired.json()["marked"] == 1
                    stale_finish = client.post(
                        "/__simulation/control",
                        json={"operation": "finish_notification_lease",
                              "text": leased.json()["job_id"]}, headers=headers,
                    )
                    assert stale_finish.status_code == 422
                    original_unknown = client.post(
                        "/__simulation/control",
                        json={"operation": "read_original_notification",
                              "text": leased.json()["job_id"]}, headers=headers,
                    )
                    assert original_unknown.status_code == 200, original_unknown.text
                    assert original_unknown.json() == {"state": "UNKNOWN", "result_available": 0}
                    repeat_unknown = client.post(
                        "/__simulation/control",
                        json={"operation": "schedule_notification"}, headers=headers,
                    )
                    assert repeat_unknown.status_code == 200
                    assert repeat_unknown.json() == {"discovered": 0, "processed": 0}
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    blocked_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert blocked_wait.status_code == 200, blocked_wait.text
                    blocked = client.post(
                        "/__simulation/control",
                        json={"operation": "block_notification_receiver",
                              "text": blocked_wait.json()["run_id"]}, headers=headers,
                    )
                    assert blocked.status_code == 200, blocked.text
                    receiver_check = create_engine(admin_url, hide_parameters=True)

                    def blocked_message_count() -> int:
                        with receiver_check.begin() as connection:
                            connection.execute(text(
                                "SELECT set_config('senly.environment_id',:environment,true),"
                                "set_config('senly.organization_id',:organization,true)"
                            ), {"environment": state["environment_id"],
                                "organization": state["organization_id"]})
                            return connection.scalar(text(
                                "SELECT count(*) FROM personal.notification_message WHERE event_id=:event"
                            ), {"event": blocked_wait.json()["event_id"]})

                    try:
                        time.sleep(1)
                        assert blocked_message_count() == 0
                        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as controller:
                            control_headers = {"X-Simulation-Control": session["control_secret"]}
                            membership_expired = controller.post(
                                "/__simulation/control",
                                json={"operation": "expire_notification_receiver_membership"},
                                headers=control_headers,
                            )
                            assert membership_expired.status_code == 200
                            time.sleep(1)
                            assert blocked_message_count() == 0
                            receiver_restored = controller.post(
                                "/__simulation/control",
                                json={"operation": "restore_notification_receiver"},
                                headers=control_headers,
                            )
                            assert receiver_restored.status_code == 200
                        deadline = time.monotonic() + 15
                        while blocked_message_count() == 0:
                            if time.monotonic() >= deadline:
                                raise TimeoutError("接收人恢复后没有消费原通知")
                            time.sleep(0.1)
                        assert blocked_message_count() == 1
                    finally:
                        receiver_check.dispose()
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    revoked_wait = client.post(
                        "/__simulation/control",
                        json={"operation": "create_human_wait"}, headers=headers,
                    )
                    assert revoked_wait.status_code == 200, revoked_wait.text
                    authorized_lease = client.post(
                        "/__simulation/control",
                        json={"operation": "lease_notification", "count": 30}, headers=headers,
                    )
                    assert authorized_lease.status_code == 200, authorized_lease.text
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "revoke_notification_source",
                              "text": revoked_wait.json()["run_id"]}, headers=headers,
                    ).status_code == 200
                    denied_finish = client.post(
                        "/__simulation/control",
                        json={"operation": "finish_notification_lease",
                              "text": authorized_lease.json()["job_id"]}, headers=headers,
                    )
                    assert denied_finish.status_code == 403
                    assert client.post(
                        "/__simulation/control",
                        json={"operation": "restore_notification_source",
                              "text": revoked_wait.json()["run_id"]}, headers=headers,
                    ).status_code == 200
                    accepted_finish = client.post(
                        "/__simulation/control",
                        json={"operation": "finish_notification_lease",
                              "text": authorized_lease.json()["job_id"]}, headers=headers,
                    )
                    assert accepted_finish.status_code == 200, accepted_finish.text
                    original_success = client.post(
                        "/__simulation/control",
                        json={"operation": "read_original_notification",
                              "text": authorized_lease.json()["job_id"]}, headers=headers,
                    )
                    assert original_success.status_code == 200, original_success.text
                    assert original_success.json() == {"state": "SUCCEEDED", "result_available": 1}
                    assert client.post(
                        "/__simulation/control", json={"operation": "new_run"}, headers=headers
                    ).status_code == 200
                    notification_engine = create_engine(admin_url, hide_parameters=True)
                    try:
                        with notification_engine.begin() as connection:
                            connection.execute(
                                text(
                                    "SELECT set_config('senly.environment_id',:environment,true),"
                                    "set_config('senly.organization_id',:organization,true)"
                                ),
                                {
                                    "environment": state["environment_id"],
                                    "organization": state["organization_id"],
                                },
                            )
                            assert connection.scalar(
                                text(
                                    "SELECT count(*) FROM personal.notification_settings_revision "
                                    "WHERE settings_id=:settings"
                                ),
                                {"settings": saved_settings.json()["resource_id"]},
                            ) == 1
                            persisted = connection.execute(
                                text(
                                    "SELECT source_kind,source_resource_id,source_run_id,"
                                    "delivery_status,receipt_ref "
                                    "FROM personal.notification_message "
                                    "WHERE notification_id=:notification"
                                ),
                                {"notification": message.json()["notification_id"]},
                            ).one()
                            assert persisted.source_kind == "WAIT"
                            assert str(persisted.source_resource_id) == waiting.json()["wait_id"]
                            assert str(persisted.source_run_id) == waiting.json()["run_id"]
                            assert persisted.delivery_status == "Pending"
                            assert persisted.receipt_ref is None
                            consumption = connection.execute(text(
                                "SELECT c.state,j.status AS job_status,r.status AS run_status,"
                                "p.kind,result.content FROM personal.notification_consumption c "
                                "JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id) "
                                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                                "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
                                "JOIN runtime.result result ON result.environment_id=s.environment_id "
                                "AND result.organization_id=s.organization_id AND result.run_id=s.run_id "
                                "AND result.result_ref=s.result_ref "
                                "JOIN identity.principal p ON p.environment_id=r.environment_id "
                                "AND p.principal_id=r.executor_id "
                                "WHERE c.event_id=:event AND c.source_resource_id=:source"
                            ), {
                                "event": waiting.json()["event_id"],
                                "source": waiting.json()["wait_id"],
                            }).one()
                            assert consumption.state == "SUCCEEDED"
                            assert consumption.job_status == "Completed"
                            assert consumption.run_status == "Succeeded"
                            assert consumption.kind == "SERVICE"
                            assert consumption.content["notification_ids"] == [
                                message.json()["notification_id"]
                            ]
                            assert connection.scalar(text(
                                "SELECT state FROM personal.notification_consumption "
                                "WHERE event_id=:event AND job_id=:job"
                            ), {"event": stale_wait.json()["event_id"],
                                "job": leased.json()["job_id"]}) == "UNKNOWN"
                            assert connection.scalar(text(
                                "SELECT count(*) FROM personal.notification_message WHERE event_id=:event"
                            ), {"event": stale_wait.json()["event_id"]}) == 0
                            unknown_job = connection.execute(text(
                                "SELECT r.status,s.result_ref FROM personal.notification_delivery_attempt a "
                                "JOIN runtime.run r ON r.environment_id=a.environment_id "
                                "AND r.organization_id=a.organization_id AND r.run_id=a.delivery_run_id "
                                "JOIN runtime.step s ON s.environment_id=a.environment_id "
                                "AND s.organization_id=a.organization_id AND s.run_id=a.delivery_run_id "
                                "AND s.step_id=a.delivery_step_id WHERE a.attempt_id=:attempt"
                            ), {"attempt": unknown_event["attempt_id"]}).one()
                            assert unknown_job.status == "Running" and unknown_job.result_ref is None
                            assert connection.scalar(text(
                                "SELECT count(*) FROM personal.notification_delivery_attempt "
                                "WHERE notification_id=:notification"
                            ), {"notification": unknown_event["notification_id"]}) == 1
                            outbox = connection.execute(text(
                                "SELECT o.event_type,o.message_version,o.delivery_status,"
                                "o.attempt_id,a.object_version,a.event_type AS audit_type,"
                                "a.occurred_at=o.occurred_at AS matching_time "
                                "FROM personal.notification_outbox o JOIN governance.audit_event a "
                                "ON a.environment_id=o.environment_id "
                                "AND a.organization_id=o.organization_id AND a.event_id=o.audit_ref "
                                "WHERE o.notification_id=:notification ORDER BY o.message_version"
                            ), {"notification": unknown_event["notification_id"]}).all()
                            assert [row.event_type for row in outbox] == [
                                "notification.message.create", "notification.send_unknown",
                                "notification.delivered",
                            ]
                            assert [row.delivery_status for row in outbox] == [
                                "Pending", "Unknown", "Delivered",
                            ]
                            assert all(
                                row.message_version == row.object_version
                                and row.event_type == row.audit_type and row.matching_time
                                for row in outbox
                            )
                            assert outbox[0].attempt_id is None
                            assert str(outbox[1].attempt_id) == unknown_event["attempt_id"]
                            assert str(outbox[2].attempt_id) == unknown_event["attempt_id"]
                            confirmation_fact = connection.execute(text(
                                "SELECT c.received_at,r.finished_at,r.source_receipt_ref "
                                "FROM personal.notification_delivery_confirmation c "
                                "JOIN personal.notification_delivery_receipt r "
                                "USING(environment_id,organization_id,attempt_id,notification_id,"
                                "receiver_id,channel) WHERE c.attempt_id=:attempt"
                            ), {"attempt": unknown_event["attempt_id"]}).one()
                            assert confirmation_fact.received_at == confirmation_fact.finished_at
                            assert confirmation_fact.source_receipt_ref.startswith(
                                "urn:senly:notification-confirmation:"
                            )
                            case_outbox = connection.execute(text(
                                "SELECT event_type,delivery_status,attempt_id FROM "
                                "personal.notification_outbox WHERE notification_id=:notification "
                                "ORDER BY message_version"
                            ), {"notification": case_notification_id}).all()
                            assert [row.event_type for row in case_outbox] == [
                                "notification.message.create", "notification.read",
                                "notification.sent", "notification.delivered",
                            ]
                            assert [row.delivery_status for row in case_outbox] == [
                                "Pending", "Pending", "Sent", "Delivered",
                            ]
                            assert case_outbox[0].attempt_id is None
                            assert case_outbox[1].attempt_id is None
                            assert case_outbox[2].attempt_id == case_outbox[3].attempt_id
                            old_scope_confirmation = connection.execute(text(
                                "SELECT recipient_scope_id,recipient_scope_version "
                                "FROM personal.notification_delivery_confirmation "
                                "WHERE attempt_id=:attempt"
                            ), {"attempt": scope_event["attempt_id"]}).one()
                            assert str(old_scope_confirmation.recipient_scope_id) == (
                                original_confirmation_scope["scope_id"]
                            )
                            assert str(old_scope_confirmation.recipient_scope_version) == (
                                original_confirmation_scope["scope_version"]
                            )
                            assert connection.scalar(
                                text(
                                    "SELECT count(*) FROM personal.notification_read_receipt "
                                    "WHERE notification_id=:notification"
                                ),
                                {"notification": notification_id},
                            ) == 1
                            policy_id = notification_policies["references"][
                                "allowed_event_policy_ref"
                            ]
                            connection.execute(
                                text(
                                    "SELECT personal.lock_notification_policy_exclusive("
                                    "CAST(:environment AS uuid),CAST(:organization AS uuid),"
                                    "CAST(:policy AS uuid))"
                                ),
                                {
                                    "environment": state["environment_id"],
                                    "organization": state["organization_id"],
                                    "policy": policy_id,
                                },
                            )
                            connection.execute(
                                text(
                                    "UPDATE personal.notification_policy SET revoked_at=now() "
                                    "WHERE policy_id=:policy"
                                ),
                                {"policy": policy_id},
                            )
                        denied_settings = client.post(
                            "/api/v1/notifications",
                            json=settings_input,
                            headers={
                                **headers, "Idempotency-Key": "SIMULATED-notification-revoked"
                            },
                        )
                        assert denied_settings.status_code == 403
                        select_notification_scope(client, state, headers, "SIMULATED-revoked-policy-scope")
                        with connect_sse(
                            client, "GET", "/api/v1/notifications/stream", timeout=1,
                        ) as policy_stream:
                            with pytest.raises(httpx.ReadTimeout):
                                next(policy_stream.iter_sse())
                        assert client.get("/api/v1/session").status_code == 200
                    finally:
                        notification_engine.dispose()
                    policy_input = {
                        "processing_region": "SIMULATED",
                        "provider": "SIMULATED",
                        "task_retention": "30 days",
                        "audit_retention": "365 days",
                        "personal_memory": "disabled",
                        "export_permission": "authorized",
                        "effective_version": "SIMULATED-1",
                        "frozen_retention": "30 days",
                        "export_record": "required",
                        "region_policy_version": "SIMULATED-1",
                    }
                    policy = client.post(
                        "/api/v1/context/data-processing-policy",
                        json=policy_input,
                        headers={**headers, "Idempotency-Key": "SIMULATED-context-policy"},
                    )
                    assert policy.status_code == 200
                    reread = client.get("/api/v1/context/data-processing-policy")
                    assert reread.status_code == 200
                    assert reread.json()["policy_id"] == policy.json()["policy_id"]
                    assert reread.json()["effective_version"] == policy_input["effective_version"]
                    desktop_input = {
                        "shortcut_key": "Alt+Space",
                        "tray_entry": True,
                        "floating_entry": True,
                        "voice_input": False,
                        "voice_output": False,
                        "default_authorization": False,
                        "quiet_period": "none",
                        "lock_screen_hide": True,
                        "auto_read": False,
                        "continuous_listening": False,
                        "reading_speed": "normal",
                    }
                    desktop = client.post(
                        "/api/v1/desktop/settings",
                        json=desktop_input,
                        headers={**headers, "Idempotency-Key": "SIMULATED-desktop-settings"},
                    )
                    assert desktop.status_code == 200
                    settings = client.get("/api/v1/desktop/settings")
                    assert settings.status_code == 200
                    assert settings.json()["shortcut_key"] == desktop_input["shortcut_key"]
                    courses = client.get("/api/v1/training/courses")
                    assert courses.status_code == 200
                    assert {item["course_number"] for item in courses.json()["items"]} == {
                        "TRN-OPS-001",
                        "TRN-OPS-002",
                        "TRN-OPS-003",
                    }
                    unknown_course = client.post(
                        f"/api/v1/training/courses/{uuid4()}/progress",
                        json={"completed_chapters": [], "intent": "save"},
                        headers={**headers, "Idempotency-Key": "SIMULATED-training-unknown"},
                    )
                    assert unknown_course.status_code == 404
                    tickets = client.get("/api/v1/support/tickets")
                    assert tickets.status_code == 200
                    assert tickets.json()["items"] == []
                    denied_reply = client.post(
                        f"/api/v1/support/tickets/{uuid4()}/replies",
                        json={"content": "SIMULATED回复", "basis": "SIMULATED", "facts": []},
                        headers={**headers, "Idempotency-Key": "SIMULATED-support-denied"},
                    )
                    assert denied_reply.status_code == 403
                    pharmacy = client.get("/api/v1/pharmacy/tasks")
                    assert pharmacy.status_code == 200
                    assert pharmacy.json()["items"] == []
                    suppliers = client.get("/api/v1/suppliers/profiles")
                    assert suppliers.status_code == 200
                    assert suppliers.json()["items"] == []
                    adoption = client.get("/api/v1/adoption")
                    assert adoption.status_code == 200
                    assert adoption.json()["items"] == []
                    tools_page = client.get("/api/v1/tooling/tools")
                    assert tools_page.status_code == 200
                    assert tools_page.json()["items"] == []
                    acceptance = client.post(
                        "/api/v1/acceptances",
                        json={
                            "scene_id": "SIMULATED-runtime",
                            "scene_title": "SIMULATED运行检查",
                            "name": "SIMULATED组合验收草稿",
                            "approved_scope": "当前组织",
                            "config_version": "SIMULATED-1",
                            "fixed_count": 1,
                            "target_environment": "SIMULATED",
                            "task_set_source": "SIMULATED当前运行记录",
                            "expected_conditions": "运行记录可读取",
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-acceptance-create"},
                    )
                    assert acceptance.status_code == 201, acceptance.text
                    acceptances = client.get("/api/v1/acceptances")
                    assert acceptances.status_code == 200
                    assert acceptance.json()["acceptance_id"] in {
                        item["acceptance_id"] for item in acceptances.json()["items"]
                    }
                    object_view = client.post(
                        "/api/v1/objects",
                        json={
                            "name": "SIMULATED运行对象",
                            "kind": "OBJECT_TYPE",
                            "identifier": "simulated_run",
                            "fields_text": "run_id",
                            "relation_endpoint": "organization_id",
                            "cardinality": "many-to-one",
                            "valid_from": "2026-01-01T00:00:00Z",
                            "valid_until": None,
                            "source_mapping": "SIMULATED:runtime.run",
                            "permission": "run.read",
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-object-create"},
                    )
                    assert object_view.status_code == 201, object_view.text
                    objects = client.get("/api/v1/objects")
                    assert objects.status_code == 200
                    assert object_view.json()["object_id"] in {
                        item["object_id"] for item in objects.json()["items"]
                    }
                    recovery_input = {
                        "run_id": state["run_id"],
                        "decision": "CONTINUE",
                        "reason": "SIMULATED核对当前运行记录",
                        "checked": False,
                    }
                    recovery_headers = {**headers, "Idempotency-Key": "SIMULATED-recovery"}
                    denied_recovery = client.post(
                        "/api/v1/data/recovery", json=recovery_input, headers=recovery_headers
                    )
                    assert denied_recovery.status_code == 422
                    recovery_input["checked"] = True
                    recovery = client.post(
                        "/api/v1/data/recovery", json=recovery_input, headers=recovery_headers
                    )
                    assert recovery.status_code == 201, recovery.text
                    recovery_page = client.get("/api/v1/data/recovery")
                    assert recovery_page.status_code == 200
                    assert recovery.json()["recovery_id"] in {
                        item["recovery_id"] for item in recovery_page.json()["records"]
                    }
                    metric = client.post(
                        "/api/v1/semantics/metrics",
                        json={
                            "name": "SIMULATED运行数量",
                            "identifier": "simulated_run_count",
                            "formula": "count(run_id)",
                            "dimensions": "organization_id",
                            "unit": "次",
                            "currency": "CNY",
                            "time_boundary": "自然日",
                            "timezone": "Asia/Shanghai",
                            "owner_id": state["principal_id"],
                            "owner_name": "SIMULATED员工",
                            "source_ref": "SIMULATED:runtime.run",
                            "source_version": "SIMULATED-1",
                            "calculation_scope": "当前组织",
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-metric-create"},
                    )
                    assert metric.status_code == 201, metric.text
                    metric_page = client.get("/api/v1/semantics/metrics")
                    assert metric_page.status_code == 200
                    assert metric.json()["metric_id"] in {
                        item["metric_id"] for item in metric_page.json()["items"]
                    }
                    assert (
                        client.post(
                            receipt_path, json=receipt_input, headers={**headers, **receipt_headers}
                        ).status_code
                        == 403
                    )
                    for resource in ("cases", "work-items", "handoffs"):
                        assert client.get(f"/api/v1/{resource}/{uuid4()}").status_code == 403
                        collection = client.get("/api/v1/" + resource)
                        assert collection.status_code == 200, collection.text
                        assert isinstance(collection.json()["items"], list)
                    models = client.get("/api/v1/models")
                    assert models.status_code == 200
                    (model,) = models.json()["items"]
                    assert model["model_id"] == state["model_id"]
                    assert model["status"] == "Draft"
                    assert model["verification_state"] == "NOT_RUN"
                    assert model["active_configuration"] is None
                    assert models.json()["next_cursor"] is None
                    detail = client.get(f"/api/v1/models/{state['model_id']}")
                    assert detail.status_code == 200
                    assert detail.json() == model
                    organization_page = client.get("/api/v1/organizations")
                    assert organization_page.status_code == 200, organization_page.text
                    assert isinstance(organization_page.json()["items"], list)
                    current_session = client.get("/api/v1/session").json()
                    membership = current_session["memberships"][0]
                    selection = client.post(
                        "/api/v1/session/scope",
                        json={
                            "environment_id": state["environment_id"],
                            "organization_id": state["organization_id"],
                            "membership_id": membership["membership_id"],
                            "position_id": membership["position_id"],
                            "purpose": state["purpose"],
                            "policy_version": current_session["policy_version"],
                            "expected_scope_version": (
                                None if current_session["current_scope"] is None
                                else current_session["current_scope"]["scope_version"]
                            ),
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-management-scope"},
                    )
                    assert selection.status_code == 200
                    export_input: dict[str, object] = {
                        "filters": {}, "selected_ids": [], "purpose": state["purpose"],
                        "expected_scope_version": selection.json()["current_scope"][
                            "scope_version"
                        ],
                    }
                    for directory_kind in (
                        "organizations", "identity-mappings", "workspaces", "credential-references"
                    ):
                        export_headers = {
                            **headers, "Idempotency-Key": "SIMULATED-export-" + directory_kind
                        }
                        export = client.post(
                            f"/api/v1/{directory_kind}/export",
                            json=export_input, headers=export_headers,
                        )
                        assert export.status_code == 202, export.text
                        export_id = export.json()["export_id"]
                        export_deadline = time.monotonic() + 30
                        while True:
                            export_status = client.get(
                                f"/api/v1/{directory_kind}/export/{export_id}"
                            )
                            assert export_status.status_code == 200, export_status.text
                            if export_status.json()["state"] == "Ready":
                                break
                            if time.monotonic() >= export_deadline:
                                raise TimeoutError("SIMULATED身份导出没有完成")
                            time.sleep(0.1)
                        export_content = client.get(
                            f"/api/v1/{directory_kind}/export/{export_id}/content"
                        )
                        assert export_content.status_code == 200, export_content.text
                        assert export_content.json()["run_id"] == export.json()["run_id"]
                        assert export_content.json()["resource_kind"] == directory_kind
                    workspace = client.post(
                        "/api/v1/workspaces",
                        json={
                            "name": "SIMULATED组合工作空间",
                            "owner_id": state["principal_id"],
                            "team_id": str(uuid4()),
                            "scope_ref": state["organization_id"],
                            "members": [],
                            "sharing_policy_ref": str(uuid4()),
                            "change_policy_ref": str(uuid4()),
                            "reason": "SIMULATED管理集合检查",
                        },
                        headers={**headers, "Idempotency-Key": "SIMULATED-workspace-create"},
                    )
                    assert workspace.status_code == 201, workspace.text
                    for resource in ("cases", "work-items", "handoffs"):
                        listing = client.get("/api/v1/" + resource)
                        assert listing.status_code == 200, (resource, listing.text)
                        if resource == "cases":
                            assert listing.json()["items"][0]["case_id"] == case_id
                        else:
                            assert listing.json()["items"] == []
                        assert listing.json()["next_cursor"] is None
                        assert listing.json()["as_of"]
                    for resource in (
                        "organizations",
                        "identity-mappings",
                        "authorization-roles",
                        "service-identities",
                        "workspaces",
                        "resource-authorizations",
                        "credential-references",
                    ):
                        directory = client.get("/api/v1/" + resource)
                        if resource == "workspaces":
                            assert directory.status_code == 403
                            continue
                        assert directory.status_code == 200, (resource, directory.text)
                        assert directory.json()["items"] == []
                        assert directory.json()["next_cursor"] is None
                    snapshot = f"/api/v1/runs/{state['run_id']}/snapshot"
                    assert client.get(snapshot).status_code == 200
                    assert_simulated_upload_uses_current_source_and_original_job(
                        client,
                        admin_url,
                        state,
                        headers,
                        tmp_path / "upload-original-job.json",
                    )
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
                    assert client.get("/api/v1/models").status_code == 403
                    assert client.get("/api/v1/organizations").status_code == 403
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
                        if operation == "switch_secondary":
                            assert client.get("/api/v1/models").json()["items"] == []
                            assert (
                                client.get(f"/api/v1/models/{state['model_id']}").status_code == 403
                            )
                        if operation == "switch_primary":
                            assert (
                                client.get(f"/api/v1/models/{state['model_id']}").status_code == 200
                            )
                    worker_identity = client.post(
                        "/__simulation/control", json={"operation": "worker_identity_state"},
                        headers=headers,
                    )
                    assert worker_identity.status_code == 200
                    assert worker_identity.json()["issued_count"] >= 2
                    assert_model_read_rejects_concurrent_logout(
                        client,
                        admin_url,
                        state["environment_id"],
                        headers,
                        tmp_path / "concurrent-logout.json",
                    )
            finally:
                process.terminate()
                process.wait(timeout=15)
        assert (output / "private/browser-session.json").is_file()
        backup = create_backup(
            root, tmp_path / "backup", database.url(database.admin), database.database_name
        )
        assert backup.archive_sha256 == digest_file(tmp_path / "backup/database.dump")
        assert backup.restoration_status == "NOT_RUN"
    finally:
        database.stop()
