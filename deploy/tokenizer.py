import argparse
import hashlib
import importlib.metadata
import os
from datetime import UTC, datetime
from pathlib import Path

import tiktoken
from tiktoken.load import read_file_cached

from deploy.evidence import write_json_once

RESOURCES = {
    "cl100k_base": (
        "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
        "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    ),
    "o200k_base": (
        "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken",
        "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    ),
}


def prepare(encodings: list[str], output: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.environ["TIKTOKEN_CACHE_DIR"]).resolve()
    output = output.resolve()
    if not cache.is_relative_to(root / ".research_work"):
        raise ValueError("编码资料缓存需要位于项目专用目录")
    if not output.is_relative_to(root / ".research_work"):
        raise ValueError("编码资料回执需要位于项目专用目录")
    if output.exists():
        raise FileExistsError("编码资料回执已经存在")
    if not encodings or len(encodings) != len(set(encodings)):
        raise ValueError("需要明确且不重复的编码名称")
    if set(encodings) - RESOURCES.keys():
        raise ValueError("编码资料尚未登记")
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC)
    probe = "SIMULATED编码资料核验，包含中文English与Emoji🙂。"
    checks: list[dict[str, str | int | bool]] = []
    for name in encodings:
        url, expected_hash = RESOURCES[name]
        data = read_file_cached(url, expected_hash=expected_hash)
        encoding = tiktoken.get_encoding(name)
        tokens = encoding.encode(probe)
        if encoding.decode(tokens) != probe or not tokens:
            raise ValueError("编码资料未通过Unicode往返检查 " + name)
        checks.append(
            {
                "encoding_name": name,
                "source_url": url,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "token_count": len(tokens),
                "round_trip": True,
            }
        )
    write_json_once(
        output,
        {
            "data_mode": "SIMULATED",
            "resource_origin": "PUBLIC",
            "library_version": importlib.metadata.version("tiktoken"),
            "cache_directory": str(cache.relative_to(root)),
            "started_at": started.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "checks": checks,
        },
    )
    print("公共编码资料及Unicode往返检查通过")


def main() -> None:
    parser = argparse.ArgumentParser(description="准备登记的公共Tokenizer编码资料并核验摘要")
    parser.add_argument("--encoding", choices=tuple(RESOURCES), action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    prepare(arguments.encoding, arguments.output)


if __name__ == "__main__":
    main()
