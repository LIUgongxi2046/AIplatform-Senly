import argparse
import hashlib
import tarfile
from datetime import UTC, datetime
from io import BufferedReader
from pathlib import Path
from typing import cast

from deploy.evidence import (
    SignedEvidence,
    digest_file,
    resolve_artifact,
    verify_signature,
    write_json_once,
)


def archive_evidence(root: Path, output: Path) -> Path:
    root = root.resolve()
    output = output.resolve(strict=True)
    if not output.is_relative_to(root / ".research_work"):
        raise ValueError("工程归档需要当前项目登记的证据目录")
    receipt_path = output / "receipt.json"
    receipt = SignedEvidence.model_validate_json(receipt_path.read_text())
    verify_signature(receipt)
    members = dict(receipt.document.outputs)
    members.update({check.output_path: check.output_sha256 for check in receipt.document.checks})
    for name, digest in members.items():
        if {"private", "tmp", "postgres"}.intersection(Path(name).parts):
            raise ValueError("公开归档不能包含私有运行或测试目录")
        if digest_file(resolve_artifact(output, name)) != digest:
            raise ValueError("归档输入与签名摘要不一致 " + name)
    archive_path = output / "evidence.tar.gz"
    with tarfile.open(archive_path, "x:gz") as archive:
        for name in sorted(members):
            archive.add(resolve_artifact(output, name), arcname=name, recursive=False)
        archive.add(receipt_path, arcname="receipt.json", recursive=False)
    archive_path.chmod(0o400)
    with tarfile.open(archive_path, "r:gz") as archive:
        if (
            set(archive.getnames()) != set(members) | {"receipt.json"}
            or len(archive.getmembers()) != len(members) + 1
        ):
            raise ValueError("公开归档的实际成员与签名证据不一致")
        expected = members | {"receipt.json": digest_file(receipt_path)}
        for name, digest in expected.items():
            stream = archive.extractfile(name)
            if stream is None:
                raise ValueError("工程归档成员无法读取 " + name)
            with stream:
                if (
                    hashlib.file_digest(cast(BufferedReader, stream), "sha256").hexdigest()
                    != digest
                ):
                    raise ValueError("工程归档内容与原始摘要不一致 " + name)
    write_json_once(
        output / "archive-receipt.json",
        {
            "data_mode": "SIMULATED",
            "result": receipt.document.result,
            "archive": archive_path.name,
            "sha256": digest_file(archive_path),
            "member_count": len(members) + 1,
            "created_at": datetime.now(UTC).isoformat(),
        },
    )
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description="核验签名并归档本批公开工程证据")
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    archive = archive_evidence(Path(__file__).resolve().parents[1], arguments.output)
    print("公开证据归档已建立 " + digest_file(archive))


if __name__ == "__main__":
    main()
