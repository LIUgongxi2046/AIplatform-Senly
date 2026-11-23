import base64
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import UUID

import rfc8785
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from senly.identity.secrets import SecretProvider

type Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]

INPUT_ROOTS = (
    "services",
    "apps",
    "packages",
    "typings",
    "tests",
    "deploy",
    ".github",
    "design",
    "docs/operations",
    "docs/development",
    "docs/engineering.md",
    "planning",
    "pyproject.toml",
    "uv.lock",
    "package.json",
    "package-lock.json",
    ".npmrc",
    ".node-version",
    ".gitignore",
    "tsconfig.base.json",
    "eslint.config.mjs",
    "alembic.ini",
    ".python-version",
    "AGENTS.md",
)
IGNORED_DIRECTORIES = frozenset(
    {"node_modules", "dist", "__pycache__", ".pytest_cache", ".ruff_cache"}
)


class RecordedCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    check_id: str = Field(min_length=1)
    command: tuple[str, ...] = Field(min_length=1)
    started_at: AwareDatetime
    finished_at: AwareDatetime
    exit_code: int
    output_path: str = Field(min_length=1)
    output_sha256: Digest


class EvidenceDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = "1.0.0"
    task_id: Literal["S008-C08"] = "S008-C08"
    verification_scope: Literal["ENGINEERING_CHAIN", "COMPONENT_CHECK"]
    run_id: UUID
    environment_class: Literal["DEVELOPMENT", "VERIFICATION"]
    data_mode: Literal["SIMULATED"]
    started_at: AwareDatetime
    finished_at: AwareDatetime
    planned_checks: tuple[str, ...] = Field(min_length=1)
    checks: tuple[RecordedCommand, ...]
    inputs: dict[str, Digest]
    input_roots: tuple[str, ...] = Field(min_length=1)
    outputs: dict[str, Digest]
    data_version: str = Field(min_length=1)
    runtime_versions: dict[str, str]
    source_changes: tuple[str, ...]
    result: Literal["PASS", "FAILED", "STALE"]

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("证据结束时点早于开始时点")
        names = tuple(check.check_id for check in self.checks)
        if len(set(self.planned_checks)) != len(self.planned_checks) or len(set(names)) != len(
            names
        ):
            raise ValueError("检查计划及执行记录不能重复")
        if names != tuple(name for name in self.planned_checks if name in names):
            raise ValueError("实际检查没有遵守完整计划顺序")
        if self.result == "PASS" and (
            names != self.planned_checks
            or self.source_changes
            or any(check.exit_code != 0 for check in self.checks)
        ):
            raise ValueError("通过证据需要全部检查成功且输入保持一致")
        if self.result == "STALE" and not self.source_changes:
            raise ValueError("STALE证据需要明确变化的输入")
        return self


class SignedEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document: EvidenceDocument
    algorithm: Literal["Ed25519"] = "Ed25519"
    credential_ref: UUID
    credential_version: UUID
    environment_id: UUID
    provider_mode: Literal["SIMULATED"]
    public_key: str
    signature: str


def digest_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resolve_artifact(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve(strict=True)
    if Path(relative).is_absolute() or not candidate.is_relative_to(root.resolve()):
        raise ValueError("证据路径超出登记目录")
    return candidate


def capture_inputs(root: Path, names: tuple[str, ...] = INPUT_ROOTS) -> dict[str, str]:
    paths: set[Path] = set()
    for name in names:
        source = root / name
        if not source.exists():
            raise FileNotFoundError("检查缺少登记输入 " + name)
        if source.is_dir():
            paths.update(
                path
                for path in source.rglob("*")
                if path.is_file()
                and not IGNORED_DIRECTORIES.intersection(path.relative_to(root).parts)
                and not path.name.startswith(".env")
            )
        elif source.is_file():
            paths.add(source)
    return {
        str(path.relative_to(root)): digest_file(
            resolve_artifact(root, str(path.relative_to(root)))
        )
        for path in sorted(paths)
    }


def changed_inputs(before: dict[str, str], after: dict[str, str]) -> tuple[str, ...]:
    return tuple(
        sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    )


def write_json_once(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o400)


def record_command(
    root: Path, output: Path, check_id: str, command: tuple[str, ...], environment: dict[str, str]
) -> RecordedCommand:
    started_at = datetime.now(UTC)
    log = output / (check_id + ".log")
    with log.open("x", encoding="utf-8") as stream:
        process = subprocess.run(
            command, cwd=root, env=environment, stdout=stream, stderr=subprocess.STDOUT
        )
    log.chmod(0o400)
    result = RecordedCommand(
        check_id=check_id,
        command=command,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        exit_code=process.returncode,
        output_path=log.name,
        output_sha256=digest_file(log),
    )
    write_json_once(output / (check_id + ".json"), result.model_dump(mode="json"))
    return result


def seal_evidence(
    document: EvidenceDocument, provider: SecretProvider, credential_ref: UUID, environment_id: UUID
) -> SignedEvidence:
    if provider.mode != "SIMULATED":
        raise ValueError("当前开发证据要求明确的SIMULATED签名身份")
    secret = provider.resolve(credential_ref, environment_id, "engineering.evidence.sign")
    private_key = Ed25519PrivateKey.from_private_bytes(
        base64.b64decode(secret.value.get_secret_value(), validate=True)
    )
    payload = {
        "document": document.model_dump(mode="json"),
        "algorithm": "Ed25519",
        "credential_ref": str(credential_ref),
        "credential_version": str(secret.version_id),
        "environment_id": str(environment_id),
        "provider_mode": "SIMULATED",
        "public_key": base64.b64encode(private_key.public_key().public_bytes_raw()).decode("ascii"),
    }
    signature = private_key.sign(rfc8785.dumps(payload))
    return SignedEvidence.model_validate(
        {**payload, "signature": base64.b64encode(signature).decode("ascii")}
    )


def verify_signature(receipt: SignedEvidence) -> None:
    receipt = SignedEvidence.model_validate(receipt.model_dump(mode="json"))
    public_key = Ed25519PublicKey.from_public_bytes(
        base64.b64decode(receipt.public_key, validate=True)
    )
    public_key.verify(
        base64.b64decode(receipt.signature, validate=True),
        rfc8785.dumps(receipt.model_dump(mode="json", exclude={"signature"})),
    )


def verify_evidence(root: Path, output: Path, receipt: SignedEvidence) -> None:
    receipt = SignedEvidence.model_validate(receipt.model_dump(mode="json"))
    verify_signature(receipt)
    if receipt.document.result != "PASS":
        raise ValueError("当前证据没有通过完整工程检查")
    changes = changed_inputs(
        receipt.document.inputs, capture_inputs(root, receipt.document.input_roots)
    )
    if changes:
        raise ValueError("证据输入已经变化 " + ", ".join(changes))
    for name, digest in receipt.document.outputs.items():
        if digest_file(resolve_artifact(output, name)) != digest:
            raise ValueError("证据输出摘要不一致 " + name)
    for check in receipt.document.checks:
        if digest_file(resolve_artifact(output, check.output_path)) != check.output_sha256:
            raise ValueError("实际命令输出摘要不一致 " + check.check_id)
