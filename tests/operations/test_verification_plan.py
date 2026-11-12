import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_complete_engineering_plan_contains_all_required_consumers(tmp_path: Path) -> None:
    result = subprocess.run(
        (
            sys.executable,
            "-m",
            "deploy.verify",
            "--plan",
            "--output",
            str(tmp_path / "batch"),
            "--data-version",
            "SIMULATED-C08-plan",
        ),
        cwd=ROOT,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, "完整工程检查计划入口必须可用"
    plan = json.loads(result.stdout)
    checks = {item["check_id"]: item["command"] for item in plan["checks"]}
    required = {
        "python-ruff",
        "python-format",
        "python-types",
        "python-tests",
        "database-migrate",
        "database-tests",
        "identity-postgres",
        "operations-tests",
        "design-validation",
        "plan-validation",
        "node-format",
        "node-lint",
        "node-types",
        "node-tests",
        "web-behavior",
        "web-browser",
        "node-build",
        "python-build",
        "artifact-consumers",
        "python-sbom",
        "node-sbom",
        "database-health",
        "database-backup",
    }
    assert required <= checks.keys()
    assert len(plan["checks"]) == len(checks)
    assert plan["data_mode"] == "SIMULATED"
    assert plan["verification_scope"] == "ENGINEERING_CHAIN"
    assert any("tests/acceptance" in argument for argument in checks["database-tests"])
    assert "--identity-store=postgres" in checks["identity-postgres"]
    assert checks["node-build"] == ["npm", "run", "build"]
    names = [item["check_id"] for item in plan["checks"]]
    assert names.index("node-build") < names.index("web-behavior")
    assert names.index("node-build") < names.index("web-browser")
    offline = checks["python-tests"]
    assert offline[0] == "env"
    for variable in (
        "SENLY_ENVIRONMENT_ID",
        "SENLY_DATABASE_URL",
        "SENLY_OBJECT_ENDPOINT",
        "SENLY_OBJECT_REGION",
        "SENLY_OBJECT_BUCKET",
        "SENLY_TEST_DATABASE_URL",
        "SENLY_IDENTITY_DATABASE_URL",
    ):
        assert offline[offline.index(variable) - 1] == "-u"
    assert not any("S009" in argument for command in checks.values() for argument in command)
    assert not (tmp_path / "batch").exists()


def test_engineering_output_requires_a_fresh_project_directory(tmp_path: Path) -> None:
    result = subprocess.run(
        (
            sys.executable,
            "-m",
            "deploy.verify",
            "--plan",
            "--output",
            str(ROOT / "apps"),
            "--data-version",
            "SIMULATED-C08-plan",
        ),
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
