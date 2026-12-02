import re
import shlex
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESIGN_IMPORT_PATTERN = re.compile(r"""["']((?:\.\./)+design/[^"']+)["']""")


def _stage_copies() -> dict[str, list[tuple[str | None, list[str], str]]]:
    stages: dict[str, list[tuple[str | None, list[str], str]]] = {}
    current_stage = ""
    for raw_line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("FROM "):
            tokens = shlex.split(line)
            if "AS" in tokens:
                idx = tokens.index("AS")
                current_stage = tokens[idx + 1]
            elif "as" in tokens:
                idx = tokens.index("as")
                current_stage = tokens[idx + 1]
            else:
                current_stage = tokens[1]
            stages.setdefault(current_stage, [])
            continue
        if line.upper().startswith("COPY "):
            tokens = shlex.split(line)[1:]
            from_stage: str | None = None
            filtered: list[str] = []
            for token in tokens:
                if token.startswith("--from="):
                    from_stage = token.split("=", 1)[1]
                elif not token.startswith("--"):
                    filtered.append(token)
            assert len(filtered) >= 2
            stages[current_stage].append((from_stage, filtered[:-1], filtered[-1]))
    return stages


def _covered_by_copy(relative: str, copied_sources: list[str]) -> bool:
    rel_parts = Path(relative).parts
    for source in copied_sources:
        cleaned = source.rstrip("/")
        if cleaned == relative:
            return True
        src_parts = Path(cleaned).parts
        if len(src_parts) < len(rel_parts) and rel_parts[: len(src_parts)] == src_parts:
            return True
    return False


def test_dockerfile_web_builder_copies_all_design_build_inputs() -> None:
    stages = _stage_copies()
    assert "web-builder" in stages
    builder_sources = [
        source
        for from_stage, sources, _dest in stages["web-builder"]
        if from_stage is None
        for source in sources
    ]

    referenced: set[str] = set()
    web_src = ROOT / "apps/web/src"
    for ts_file in sorted(web_src.rglob("*")):
        if ts_file.suffix not in {".ts", ".tsx"}:
            continue
        content = ts_file.read_text(encoding="utf-8")
        for match in DESIGN_IMPORT_PATTERN.finditer(content):
            specifier = match.group(1).split("?", 1)[0]
            resolved = (ts_file.parent / specifier).resolve()
            assert resolved.exists(), f"{ts_file} 引用了不存在的文件: {specifier}"
            rel = resolved.relative_to(ROOT).as_posix()
            referenced.add(rel)
            assert _covered_by_copy(rel, builder_sources), (
                f"Dockerfile web-builder 阶段缺少复制 {rel}"
            )

    assert len(referenced) >= 23


def test_dockerfile_runtime_and_compose_include_required_runtime_assets() -> None:
    stages = _stage_copies()
    assert "runtime" in stages
    context_sources = {
        source.rstrip("/")
        for from_stage, sources, _dest in stages["runtime"]
        if from_stage is None
        for source in sources
    }
    for required in (
        ".python-version",
        "pyproject.toml",
        "uv.lock",
        "alembic.ini",
        "services",
        "deploy",
        "packages/contracts",
        "design/lld",
        "LICENSE",
    ):
        assert required in context_sources

    from_web_builder = {
        source.rstrip("/")
        for from_stage, sources, _dest in stages["runtime"]
        if from_stage == "web-builder"
        for source in sources
    }
    assert "/app/apps/web/dist/app" in from_web_builder
    assert "/app/node_modules" in from_web_builder

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert '"${SENLY_DEMO_WEB_PORT:-5199}:${SENLY_DEMO_WEB_PORT:-5199}"' in compose
    assert 'SENLY_DEMO_WEB_PORT: "${SENLY_DEMO_WEB_PORT:-5199}"' in compose


def test_pyproject_runtime_dependencies_cover_no_dev_startup() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = [
        re.split(r"[<>=!~;\[]", item.strip(), maxsplit=1)[0].lower()
        for item in pyproject["project"]["dependencies"]
    ]
    assert "markdown-it-py" in deps
    assert "httpx" in deps

    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = {package["name"] for package in lock["package"]}
    assert {"markdown-it-py", "httpx"} <= packages


def test_runtime_and_deploy_have_no_tests_imports() -> None:
    for directory in ("deploy", "services/platform/src", "services/device-executor"):
        for py_file in sorted((ROOT / directory).rglob("*.py")):
            content = py_file.read_text(encoding="utf-8")
            assert re.search(r"^\s*(?:from|import)\s+tests\b", content, re.MULTILINE) is None, (
                f"{py_file.relative_to(ROOT)} 不得直接导入 tests/"
            )
            assert "import_module(\"tests." not in content and "import_module('tests." not in content
