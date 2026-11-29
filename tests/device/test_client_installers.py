import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from senly.contracts.registry import SchemaRegistry
from senly.desktop.api import install_desktop
from senly.desktop.service import seed_reference_data
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from sqlalchemy import create_engine


def _desktop_ctx(
    environment_id: UUID, organization_id: UUID, principal_id: UUID, action: str
) -> TrustedExecutionContext:
    now = datetime.now(UTC)
    return TrustedExecutionContext(
        environment_id=environment_id,
        organization_id=organization_id,
        resource_id=UUID(int=0),
        action=action,
        purpose="desktop-installer-verification",
        initiator_id=principal_id,
        executor_id=principal_id,
        department_id=None,
        responsible_employee_id=principal_id,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=now,
    )


@contextmanager
def _release_app(releases_dir: Path):
    root = Path(__file__).resolve().parents[2]
    env_id = uuid4()
    org_id = uuid4()
    actor_id = uuid4()
    admin_url = os.environ["SENLY_DATABASE_URL"]
    desktop_url = str(
        create_engine(admin_url, hide_parameters=True).url.set(username="senly_desktop")
    )
    engine = create_engine(desktop_url, hide_parameters=True)
    seed_reference_data(engine, env_id, org_id, actor_id=actor_id, releases_dir=releases_dir)

    app = FastAPI()

    @app.middleware("http")
    async def attach_request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        return await call_next(request)

    def authorize(
        request: Request,
        resource: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del request, resource, credentials
        now = datetime.now(UTC)
        ident = AuthenticatedIdentity(
            principal_id=actor_id,
            issuer="https://iam.localhost",
            subject="senly.employee",
            client_id="senly-web-simulation",
            transport="BEARER",
            issued_at=now,
            expires_at=now + timedelta(hours=1),
            token_id="installer-test",
            session_digest=None,
        )
        return ident, _desktop_ctx(env_id, org_id, actor_id, action)

    shared_doc = json.loads((root / "design/lld/shared.schema.json").read_text("utf-8"))
    other_docs = [
        doc
        for path in sorted((root / "design/lld").glob("*.schema.json"))
        if path.name != "shared.schema.json"
        for doc in (json.loads(path.read_text("utf-8")),)
        if "$id" in doc
    ]
    registry = SchemaRegistry(shared_doc, other_docs)
    now = datetime.now(UTC)
    policies = SimulatedRetentionPolicySource(
        (
            RetentionPolicy(
                environment_id=env_id,
                organization_id=org_id,
                retention_policy_id=uuid4(),
                source_ref="urn:senly:retention:test-desktop",
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=30),
            ),
        )
    )
    install_desktop(
        app,
        engine=engine,
        audit=AuditStore(registry),
        policies=policies,
        authorize=authorize,
        releases_dir=releases_dir,
    )
    try:
        with TestClient(app) as client:
            yield client, releases_dir
    finally:
        engine.dispose()


def test_heysenly_multiplatform_installers_build_download_verify_and_detect_tampering() -> None:
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        ["npm", "--prefix", str(root / "apps/desktop"), "run", "package:all"],
        check=True,
    )
    source_releases = root / ".research_work" / "releases" / "heysenly"
    index_data = json.loads((source_releases / "releases-index.json").read_text("utf-8"))
    platforms = {item["platform"]: item for item in index_data["releases"]}
    assert set(platforms) == {"Windows", "macOS-arm64", "macOS-x64"}

    with tempfile.TemporaryDirectory(dir=root / ".research_work") as tmp:
        test_releases = Path(tmp) / "releases"
        shutil.copytree(source_releases, test_releases)

        with _release_app(test_releases) as (client, _):
            resp = client.get("/api/v1/desktop/client-releases")
            assert resp.status_code == 200
            items = resp.json()["items"]
            assert {item["platform"] for item in items} == {"Windows", "macOS-arm64", "macOS-x64"}
            assert all(item["state"] == "Available" for item in items)

            for item in items:
                rid = item["release_id"]
                verify_resp = client.post(f"/api/v1/desktop/client-releases/{rid}/verify")
                assert verify_resp.status_code == 200, verify_resp.text
                verify_body = verify_resp.json()
                assert verify_body["verified"] is True
                assert verify_body["missing_entries"] == []
                assert verify_body["expected_sha256"] == item["checksum"]

                dl_resp = client.get(f"/api/v1/desktop/client-releases/{rid}/download")
                assert dl_resp.status_code == 200
                assert dl_resp.headers["x-checksum-sha256"] == item["checksum"]
                assert hashlib.sha256(dl_resp.content).hexdigest() == item["checksum"]
                with zipfile.ZipFile(io.BytesIO(dl_resp.content)) as zf:
                    names = set(zf.namelist())
                    assert {"manifest.json", "package.json", "app/dist/cli.js"} <= names
                    if item["platform"] == "Windows":
                        assert {
                            "install-win.ps1",
                            "HeySenly.exe",
                            "resources/app/dist/cli.js",
                        } <= names
                        win_stage = Path(tmp) / "win-cli-check"
                        win_stage.mkdir(exist_ok=True)
                        for member in names:
                            if member.startswith("app/") and not member.endswith("/"):
                                dest = win_stage / member
                                dest.parent.mkdir(parents=True, exist_ok=True)
                                dest.write_bytes(zf.read(member))
                        cli_proc = subprocess.run(
                            ["node", "app/dist/cli.js", "--help"],
                            cwd=win_stage,
                            capture_output=True,
                            text=True,
                            check=True,
                        )
                        assert "HeySenly Desktop CLI" in cli_proc.stdout
                    else:
                        assert {
                            "install-macos.sh",
                            "HeySenly.app/Contents/Info.plist",
                            "HeySenly.app/Contents/MacOS/HeySenly",
                            "HeySenly.app/Contents/Resources/app/dist/cli.js",
                        } <= names

            target = next(i for i in items if i["platform"] == "macOS-arm64")
            tampered_file = test_releases / platforms["macOS-arm64"]["file_name"]
            tampered_file.write_bytes(b"corrupted-archive-bytes")

            bad_verify = client.post(
                f"/api/v1/desktop/client-releases/{target['release_id']}/verify"
            )
            assert bad_verify.status_code == 200
            assert bad_verify.json()["verified"] is False

            bad_dl = client.get(
                f"/api/v1/desktop/client-releases/{target['release_id']}/download"
            )
            assert bad_dl.status_code == 409
            assert bad_dl.json()["code"] == "RELEASE_CHECKSUM_MISMATCH"
