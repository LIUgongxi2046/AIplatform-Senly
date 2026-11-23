import json
import os
import subprocess
import sys
from pathlib import Path

from deploy.tokenizer import RESOURCES

ROOT = Path(__file__).resolve().parents[2]


def test_public_encoding_preparation_uses_real_data_and_unicode(tmp_path: Path) -> None:
    environment = dict(os.environ)
    environment["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".research_work/tiktoken-cache")
    output = tmp_path / "tokenizer.json"
    result = subprocess.run(
        (
            sys.executable,
            "-m",
            "deploy.tokenizer",
            "--encoding",
            "cl100k_base",
            "--encoding",
            "o200k_base",
            "--output",
            str(output),
        ),
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    receipt = json.loads(output.read_text())
    assert receipt["cache_directory"] == ".research_work/tiktoken-cache"
    assert receipt["resource_origin"] == "PUBLIC"
    assert {item["encoding_name"] for item in receipt["checks"]} == set(RESOURCES)
    assert all(item["round_trip"] and item["token_count"] > 0 for item in receipt["checks"])
    assert {item["sha256"] for item in receipt["checks"]} == {
        value[1] for value in RESOURCES.values()
    }
    assert output.stat().st_mode & 0o777 == 0o400


def test_encoding_preparation_rejects_external_cache_and_unknown_names(tmp_path: Path) -> None:
    environment = dict(os.environ)
    environment["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".s/invalid-encoding-cache")
    output = tmp_path / "tokenizer.json"
    for name in ("cl100k_base", "unregistered-encoding"):
        result = subprocess.run(
            (sys.executable, "-m", "deploy.tokenizer", "--encoding", name, "--output", str(output)),
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0
        assert not output.exists()
