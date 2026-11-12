import argparse
import hashlib
import importlib
import json
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any


def import_wheel(wheel: Path) -> None:
    wheel = wheel.resolve(strict=True)
    sys.path.insert(0, str(wheel))
    for name in (
        "senly.configuration",
        "senly.contracts.models",
        "senly.identity.application",
        "senly.runtime.service",
        "senly_device.application",
    ):
        module = importlib.import_module(name)
        if module.__file__ is None or not module.__file__.startswith(str(wheel) + "/"):
            raise ValueError("导入来源没有使用本批wheel制品 " + name)
    print(json.dumps({"result": "PASS", "wheel": wheel.name, "imports": 5}))


def check_artifacts(root: Path, output: Path) -> dict[str, Any]:
    wheels = tuple((output / "python-dist").glob("*.whl"))
    archives = tuple((output / "python-dist").glob("*.tar.gz"))
    if len(wheels) != 1 or len(archives) != 1:
        raise ValueError("每批Python构建需要唯一wheel及sdist")
    wheel = wheels[0]
    package_roots = {
        "senly": root / "services/platform/src/senly",
        "senly_device": root / "services/device-executor/senly_device",
    }
    source_count = 0
    with zipfile.ZipFile(wheel) as archive:
        if archive.testzip() is not None:
            raise ValueError("wheel制品校验失败")
        for package, source_root in package_roots.items():
            for source in source_root.rglob("*.py"):
                name = str(Path(package) / source.relative_to(source_root))
                if archive.read(name) != source.read_bytes():
                    raise ValueError("wheel内容与本批源文件不一致 " + name)
                source_count += 1
    with tarfile.open(archives[0], "r:gz") as archive:
        files = {
            str(Path(member.name).relative_to(Path(member.name).parts[0]))
            for member in archive.getmembers()
            if member.isfile()
        }
        if not {"pyproject.toml", "uv.lock", "alembic.ini"} <= files:
            raise ValueError("sdist缺少工程或迁移输入")
    subprocess.run(
        (sys.executable, str(Path(__file__).resolve()), "import-wheel", "--wheel", str(wheel)),
        cwd=root,
        check=True,
    )
    manifest = json.loads((root / "packages/contracts/package.json").read_text())
    imports = [manifest["name"] + ("" if name == "." else name[1:]) for name in manifest["exports"]]
    subprocess.run(
        (
            "node",
            "--input-type=module",
            "--eval",
            "for (const name of JSON.parse(process.argv[1])) await import(name)",
            json.dumps(imports),
        ),
        cwd=root,
        check=True,
    )
    required = (
        root / "apps/web/dist/web.js",
        root / "apps/web/dist/app/index.html",
        root / "apps/desktop/dist/main.js",
        root / "apps/desktop/dist/preload.cjs",
        root / "apps/browser-extension/dist/index.js",
    )
    for path in required:
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("缺少非空正式构建制品 " + str(path.relative_to(root)))
    sboms: dict[str, int] = {}
    for name in ("python-sbom", "node-sbom"):
        document = json.loads((output / (name + ".log")).read_text())
        if document["bomFormat"] != "CycloneDX" or not document["components"]:
            raise ValueError("依赖清单缺少实际组件 " + name)
        sboms[name] = len(document["components"])
    for workspace in ("apps/web", "apps/desktop", "apps/browser-extension", "packages/contracts"):
        shutil.copytree(root / workspace / "dist", output / "artifacts" / workspace / "dist")
    result = {
        "result": "PASS",
        "data_mode": "SIMULATED",
        "wheel": wheel.name,
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "source_files_read": source_count,
        "python_imports": 5,
        "contracts_imports": len(imports),
        "sbom_components": sboms,
        "required_artifacts": [str(path.relative_to(root)) for path in required],
    }
    print(json.dumps(result, ensure_ascii=False))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="读取本批构建内容并执行制品消费者")
    parser.add_argument("operation", choices=("check", "import-wheel"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--wheel", type=Path)
    arguments = parser.parse_args()
    if arguments.operation == "import-wheel":
        if arguments.wheel is None:
            raise ValueError("需要明确本批wheel路径")
        import_wheel(arguments.wheel)
    else:
        if arguments.output is None:
            raise ValueError("需要明确本批构建目录")
        check_artifacts(Path(__file__).resolve().parents[1], arguments.output.resolve())


if __name__ == "__main__":
    main()
