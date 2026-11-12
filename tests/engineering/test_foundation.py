import importlib.metadata
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError
from senly.configuration import StorageSettings

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engineering


def test_ac_c01_installed_distribution_matches_project() -> None:
    # 使用当前工程与实际安装元数据核验构建身份。
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert importlib.metadata.version("senly-platform") == project["version"]


def test_ac_c01_storage_settings_require_explicit_configuration() -> None:
    with pytest.raises(ValidationError) as error:
        StorageSettings.model_validate({})
    assert {item["loc"][0] for item in error.value.errors()} == {
        "environment_id",
        "database_url",
        "object_endpoint",
        "object_region",
        "object_bucket",
    }


def test_ac_c01_runtime_dependencies_are_installed() -> None:
    for distribution in ("fastapi", "pydantic", "sqlalchemy", "alembic", "psycopg", "boto3"):
        assert importlib.metadata.version(distribution)


def test_ac_c01_python_lock_covers_runtime_dependencies() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    packages = {package["name"] for package in lock["package"]}
    assert {"fastapi", "pydantic", "sqlalchemy", "alembic", "psycopg", "boto3"} <= packages
