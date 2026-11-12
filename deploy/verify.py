import argparse
import base64
import fcntl
import importlib.metadata
import json
import os
import platform
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider

from deploy.database import ManagedPostgres, require_success
from deploy.evidence import (
    INPUT_ROOTS,
    EvidenceDocument,
    RecordedCommand,
    capture_inputs,
    changed_inputs,
    digest_file,
    record_command,
    seal_evidence,
    verify_evidence,
    write_json_once,
)

type Check = tuple[str, tuple[str, ...]]


def verification_plan(output: Path) -> tuple[Check, ...]:
    python = sys.executable
    uv = ("uv", "run", "--frozen")
    python_paths = ("services/platform", "services/device-executor", "tests", "deploy")
    pytest = (python, "-m", "pytest", "--assert=plain", "-q")
    return (
        ("python-version", (python, "--version")),
        ("uv-version", ("uv", "--version")),
        ("node-version", ("node", "--version")),
        ("npm-version", ("npm", "--version")),
        ("python-environment", ("uv", "sync", "--frozen", "--check")),
        ("python-dependencies", ("uv", "pip", "check")),
        ("node-dependencies", ("npm", "ls", "--all", "--json")),
        ("python-ruff", (*uv, "ruff", "check", *python_paths)),
        ("python-format", (*uv, "ruff", "format", "--check", *python_paths)),
        ("python-types", (*uv, "pyright")),
        ("design-validation", (python, "design/validate_design_documents.py")),
        ("plan-validation", (python, "planning/validate_plan.py")),
        ("node-format", ("npm", "run", "format:check")),
        ("web-format", ("npm", "exec", "--", "prettier", "--check", "tests/web")),
        ("node-lint", ("npm", "run", "lint")),
        ("node-types", ("npm", "run", "typecheck")),
        ("node-tests", ("npm", "test")),
        ("database-migrate", (python, "-m", "alembic", "upgrade", "head")),
        ("database-roles", (python, "-m", "deploy.database", "roles")),
        (
            "database-health",
            (
                python,
                "-m",
                "deploy.database",
                "health",
                "--output",
                str(output / "database-health-observation.json"),
            ),
        ),
        (
            "database-tests",
            (
                *pytest,
                "tests/integration",
                "tests/acceptance",
                "--identity-store=postgres",
                "--basetemp=" + str(output / "tmp/database"),
            ),
        ),
        (
            "identity-postgres",
            (
                *pytest,
                "tests/security",
                "--identity-store=postgres",
                "--basetemp=" + str(output / "tmp/identity"),
            ),
        ),
        (
            "runtime-memory",
            (
                *pytest,
                "tests/acceptance/S008-FR12",
                "--identity-store=memory",
                "--basetemp=" + str(output / "tmp/runtime-memory"),
            ),
        ),
        (
            "scope-memory",
            (
                *pytest,
                "tests/acceptance/S008-FR14",
                "--identity-store=memory",
                "--basetemp=" + str(output / "tmp/scope-memory"),
            ),
        ),
        (
            "operations-tests",
            (
                *pytest,
                "tests/operations",
                "--basetemp=" + str(output / "tmp/operations"),
            ),
        ),
        (
            "database-backup",
            (
                python,
                "-m",
                "deploy.backup",
                "--mode",
                "SIMULATED",
                "--output",
                str(output / "private/backup"),
            ),
        ),
        ("node-build", ("npm", "run", "build")),
        ("web-behavior", ("npm", "run", "test", "--workspace", "@senly/web")),
        ("web-browser", ("node", "--test", "tests/web/browser.check.mjs")),
        ("python-build", ("uv", "build", "--out-dir", str(output / "python-dist"))),
        (
            "python-sbom",
            ("uv", "export", "--frozen", "--format", "cyclonedx1.5", "--quiet"),
        ),
        (
            "node-sbom",
            (
                "npm",
                "sbom",
                "--sbom-format",
                "cyclonedx",
                "--package-lock-only",
                "--loglevel=error",
            ),
        ),
        (
            "artifact-consumers",
            (python, "-m", "deploy.artifacts", "check", "--output", str(output)),
        ),
        (
            "python-tests",
            (
                "env",
                "-u",
                "SENLY_ENVIRONMENT_ID",
                "-u",
                "SENLY_DATABASE_URL",
                "-u",
                "SENLY_OBJECT_ENDPOINT",
                "-u",
                "SENLY_OBJECT_REGION",
                "-u",
                "SENLY_OBJECT_BUCKET",
                "-u",
                "SENLY_TEST_DATABASE_URL",
                "-u",
                "SENLY_IDENTITY_DATABASE_URL",
                *pytest,
                "--basetemp=" + str(output / "tmp/offline"),
            ),
        ),
    )


def validate_output(root: Path, output: Path) -> Path:
    output = output.resolve()
    if not output.is_relative_to(root / ".research_work"):
        raise ValueError("工程证据目录必须位于项目专用中间结果目录")
    if output.exists():
        raise FileExistsError("工程证据需要全新批次目录")
    return output


def run_verification(root: Path, output: Path, data_version: str) -> EvidenceDocument:
    output = validate_output(root, output)
    output.mkdir(parents=True, mode=0o700)
    temporary = output / "tmp"
    temporary.mkdir(mode=0o700)
    (output / "private").mkdir(mode=0o700)
    environment = dict(os.environ)
    environment["TMPDIR"] = str(temporary)
    environment["UV_CACHE_DIR"] = str(root / ".research_work/uv-cache")
    environment["UV_SYSTEM_CERTS"] = "true"
    environment["TIKTOKEN_CACHE_DIR"] = str(root / ".research_work/tiktoken-cache")
    environment["PATH"] = str(Path(sys.executable).parent) + os.pathsep + environment["PATH"]
    plan = verification_plan(output)
    names = tuple(name for name, _ in plan)
    boundary = names.index("database-migrate")
    planned = (
        *names[:boundary],
        "postgres-init",
        "postgres-start",
        "database-create",
        *names[boundary:],
        "postgres-status",
        "postgres-stop",
    )
    checks: list[RecordedCommand] = []

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        position = planned.index(name)
        previous = planned.index(checks[-1].check_id) if checks else -1
        if position <= previous or (
            name not in {"postgres-status", "postgres-stop"} and position != previous + 1
        ):
            raise ValueError("实际检查顺序与本批完整计划不一致")
        result = record_command(root, output, name, command, environment)
        checks.append(result)
        print(json.dumps({"check_id": name, "exit_code": result.exit_code}), flush=True)
        return result

    started_at = datetime.now(UTC)
    run_id = uuid4()
    before = capture_inputs(root)
    source_context = root / ".research_work/source-context.json"
    if source_context.exists():
        context = json.loads(source_context.read_text())
        if context["source_hashes"] != before or context["verification_root"] != str(root):
            raise ValueError("隔离工程输入与登记的固定版本不一致")
        write_json_once(output / "source-context.json", context)
    write_json_once(output / "inputs.json", before)
    write_json_once(output / "plan.json", {"checks": planned, "data_version": data_version})
    database = ManagedPostgres(root, output, run_id, record)
    completed = False
    try:
        for name, command in plan[:boundary]:
            require_success(record(name, command))
        database.start()
        environment["SENLY_DATABASE_URL"] = database.url(database.admin).render_as_string(
            hide_password=False
        )
        environment["SENLY_TEST_DATABASE_URL"] = environment["SENLY_DATABASE_URL"]
        environment["SENLY_IDENTITY_DATABASE_URL"] = database.url(
            "senly_c08_identity"
        ).render_as_string(hide_password=False)
        environment["SENLY_C08_DATABASE_NAME"] = database.database_name
        for name, command in plan[boundary:]:
            require_success(record(name, command))
        completed = True
    finally:
        try:
            database.stop()
        finally:
            changes = changed_inputs(before, capture_inputs(root))
            succeeded = (
                completed
                and tuple(check.check_id for check in checks) == planned
                and all(check.exit_code == 0 for check in checks)
            )
            result = "FAILED"
            if changes:
                result = "STALE"
            elif succeeded:
                result = "PASS"
            outputs = {
                str(path.relative_to(output)): digest_file(path)
                for path in sorted(output.rglob("*"))
                if path.is_file()
                and not {"postgres", "tmp", "private"}.intersection(path.relative_to(output).parts)
            }
            document = EvidenceDocument(
                verification_scope="ENGINEERING_CHAIN",
                run_id=run_id,
                environment_class="DEVELOPMENT",
                data_mode="SIMULATED",
                started_at=started_at,
                finished_at=datetime.now(UTC),
                planned_checks=planned,
                checks=tuple(checks),
                inputs=before,
                input_roots=INPUT_ROOTS,
                outputs=outputs,
                data_version=data_version,
                runtime_versions={
                    "python": platform.python_version(),
                    "platform": platform.platform(),
                    "senly-platform": importlib.metadata.version("senly-platform"),
                },
                source_changes=changes,
                result=result,
            )
            key = Ed25519PrivateKey.generate()
            environment_id, consumer_id, credential_ref = uuid4(), uuid4(), uuid4()
            now = datetime.now(UTC)
            version = SecretVersion(
                credential_ref=credential_ref,
                version_id=uuid4(),
                environment_id=environment_id,
                consumer_ids=frozenset({consumer_id}),
                purpose="engineering.evidence.sign",
                valid_from=now - timedelta(seconds=1),
                valid_until=now + timedelta(days=1),
                revoked_at=None,
                value=SecretStr(base64.b64encode(key.private_bytes_raw()).decode("ascii")),
            )
            provider = SimulatedSecretProvider(consumer_id, (version,))
            receipt = seal_evidence(document, provider, credential_ref, environment_id)
            write_json_once(output / "receipt.json", receipt.model_dump(mode="json"))
            print(json.dumps({"result": document.result, "receipt": str(output / "receipt.json")}))
    verify_evidence(root, output, receipt)
    return document


def main() -> None:
    parser = argparse.ArgumentParser(description="执行完整S008工程检查并保存不可变证据")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--data-version", required=True)
    arguments = parser.parse_args()
    if not arguments.data_version.startswith("SIMULATED-"):
        raise ValueError("工程检查需要明确SIMULATED数据版本")
    root = Path(__file__).resolve().parents[1]
    output = validate_output(root, arguments.output)
    if arguments.plan:
        print(
            json.dumps(
                {
                    "data_mode": "SIMULATED",
                    "verification_scope": "ENGINEERING_CHAIN",
                    "checks": [
                        {"check_id": name, "command": command}
                        for name, command in verification_plan(output)
                    ],
                }
            )
        )
        return
    lock_path = root / ".research_work/verification/engineering.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_verification(root, output, arguments.data_version)


if __name__ == "__main__":
    main()
