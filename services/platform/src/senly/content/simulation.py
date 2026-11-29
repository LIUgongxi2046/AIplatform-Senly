from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, TextIO, TypedDict
from uuid import UUID

import boto3
from botocore.config import Config
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.registry import SchemaRegistry
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.runtime.results import ResultStore
from senly.runtime.service import RunService
from senly.runtime.simulation_parse import (
    PARSE_INPUT_SCHEMA,
    DocumentAuthority,
    simulated_parse_manifest,
)
from senly.runtime.stream import StreamStore

from .api import CollectionAuthority, RunAuthority, install_completion, install_uploads
from .completion import PolicyFormatInspector, UploadCompletionService
from .documents import authorize_parse_document
from .inspection import inspect_markdown
from .office import (
    DOCX_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
    SimulatedDocxInspector,
    SimulatedXlsxInspector,
)
from .uploads import UploadService

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

OFFICE_LIBREOFFICE_SHA256 = "0a2b73a4c4b1a73a855112a1099064c55b96a3fb223a889573126e4569da0f6a"
OFFICE_FONT_MANIFEST_SHA256 = "632c31bfc173f127d7fbff665e9ea9fc937cb4e88818ce02534fe7f872934609"
OFFICE_SANDBOX_EXECUTABLE_SHA256 = (
    "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08"
)
OFFICE_SANDBOX_POLICY_SHA256 = "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08"
PROJECT_ROOT = Path(__file__).resolve().parents[5]


class _OfficeArguments(TypedDict):
    executable: Path
    executable_sha256: str
    font_manifest: Path
    font_manifest_sha256: str
    sandbox_executable: Path
    sandbox_executable_sha256: str
    sandbox_policy: Path
    sandbox_policy_sha256: str
    scratch_directory: Path
    policy_id: UUID
    policy_version: int
    max_expanded_bytes: int
    timeout_seconds: int


@dataclass(frozen=True)
class SimulatedSourceAuthority:
    source_id: UUID
    source_version: str
    license_ref: UUID
    retention_policy_id: UUID
    acl_version: int
    purpose: str
    max_bytes: int
    max_pages: int


@dataclass(frozen=True)
class SimulatedContentConfig:
    engine: Engine
    storage: S3Client
    bucket: str
    public_origin: str
    environment_id: UUID
    organization_id: UUID
    policy_id: UUID
    policy_version: int
    authority: SimulatedSourceAuthority
    application_id: UUID
    manifest_id: UUID
    queue: str
    node_key: str
    run_lifetime_seconds: int
    lifetime_seconds: int
    scratch_directory: Path
    docx_executable: Path
    font_manifest: Path
    sandbox_executable: Path = Path("/usr/bin/sandbox-exec")
    sandbox_policy: Path = PROJECT_ROOT / "deploy" / "office-network.sb"
    max_expanded_bytes: int = 10_000_000
    inspection_timeout_seconds: int = 90


@dataclass(frozen=True)
class SimulatedContent:
    config: SimulatedContentConfig
    uploads: UploadService
    completion: UploadCompletionService

    def install(
        self,
        application: FastAPI,
        schemas: SchemaRegistry,
        collection_authority: CollectionAuthority,
        run_authority: RunAuthority,
    ) -> None:
        install_uploads(
            application,
            self.uploads,
            schemas,
            collection_authority,
            self.config.scratch_directory,
        )
        install_completion(
            application, self.completion, schemas, collection_authority, run_authority
        )


class SimulatedObjectStorage:
    def __init__(
        self,
        process: subprocess.Popen[str],
        client: S3Client,
        bucket: str,
        port: int,
        directory: Path,
        log_path: Path,
        log_file: TextIO,
    ) -> None:
        self.process = process
        self.client = client
        self.bucket = bucket
        self.port = port
        self.directory = directory
        self.log_path = log_path
        self.log_file = log_file
        self.started_at = datetime.now(UTC)
        self.closed_at: datetime | None = None

    def __enter__(self) -> SimulatedObjectStorage:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def state(self) -> dict[str, Any]:
        return {
            "pid": self.process.pid,
            "port": self.port,
            "bucket": self.bucket,
            "running": self.process.poll() is None,
            "exit_code": self.process.returncode,
            "log_path": str(self.log_path),
            "started_at": self.started_at.isoformat(),
            "closed_at": None if self.closed_at is None else self.closed_at.isoformat(),
        }

    def close(self) -> None:
        try:
            if self.process.stdin is not None:
                self.process.stdin.close()
            self.process.wait(timeout=10)
        finally:
            try:
                self.log_file.close()
            finally:
                self.client.close()
                self.closed_at = datetime.now(UTC)


def start_simulated_object_storage(
    directory: Path,
    root: Path,
    bucket: str = "senly-fr31-simulated",
    port: int | None = None,
    log_path: Path | None = None,
    *,
    restore: bool = False,
) -> SimulatedObjectStorage:
    directory = directory.resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("SIMULATED对象服务目录无效")
    if port is None:
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = int(reserved.getsockname()[1])
    if log_path is None:
        log_path = directory.with_name(directory.name + "-object-service.log")
    log_file = log_path.open("a", encoding="utf-8")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "senly.content.object_storage_process",
            "--server",
            str(root / "node_modules/.bin/s3rver"),
            "--directory",
            str(directory),
            "--port",
            str(port),
        ],
        stdin=subprocess.PIPE,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
    )
    with ExitStack() as cleanup:
        cleanup.callback(log_file.close)
        cleanup.callback(server.wait, timeout=10)
        cleanup.callback(server.terminate)
        if server.stdin is not None:
            cleanup.callback(server.stdin.close)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if server.poll() is not None:
                log_file.close()
                raise RuntimeError(
                    "SIMULATED对象服务启动失败：" + log_path.read_text(encoding="utf-8")[-2000:]
                )
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        else:
            raise RuntimeError("SIMULATED对象服务没有及时接受连接")
        client = boto3.client(
            "s3",
            endpoint_url=f"http://127.0.0.1:{port}",
            region_name="us-east-1",
            aws_access_key_id="S3RVER",
            aws_secret_access_key="S3RVER",
            config=Config(
                signature_version="s3v4",
                retries={"total_max_attempts": 1},
                request_checksum_calculation="when_required",
            ),
        )
        cleanup.callback(client.close)
        if restore:
            client.head_bucket(Bucket=bucket)
        else:
            client.create_bucket(Bucket=bucket)
        cleanup.pop_all()
    return SimulatedObjectStorage(server, client, bucket, port, directory, log_path, log_file)


def _require_current_policy(config: SimulatedContentConfig) -> dict[str, Any]:
    authority = config.authority
    with config.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :value, true)"),
            {"value": str(config.environment_id)},
        )
        connection.execute(
            text("SELECT set_config('senly.organization_id', :value, true)"),
            {"value": str(config.organization_id)},
        )
        row = (
            connection.execute(
                text(
                    "SELECT version, source_id, source_version, license_ref, "
                    "retention_policy_id, acl_version, purpose, allowed_media_types, "
                    "max_bytes, max_pages, revoked_at, "
                    "valid_from<=now() AND valid_until>now() AS valid "
                    "FROM content.source_policy "
                    "WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id "
                    "AND policy_id=:policy_id AND version=:version"
                ),
                {
                    "environment_id": config.environment_id,
                    "organization_id": config.organization_id,
                    "policy_id": config.policy_id,
                    "version": config.policy_version,
                },
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise ValueError("当前来源政策版本不存在")
    media_types = set(row["allowed_media_types"])
    if (
        not {
            "text/markdown",
            DOCX_MEDIA_TYPE,
            XLSX_MEDIA_TYPE,
        }
        <= media_types
    ):
        raise ValueError("当前来源政策不支持全部模拟格式")
    if (
        row["revoked_at"] is not None
        or not row["valid"]
        or row["purpose"] != authority.purpose
        or row["source_id"] != authority.source_id
        or row["source_version"] != authority.source_version
        or row["license_ref"] != authority.license_ref
        or row["retention_policy_id"] != authority.retention_policy_id
        or row["acl_version"] != authority.acl_version
        or row["max_bytes"] != authority.max_bytes
        or row["max_pages"] != authority.max_pages
    ):
        raise ValueError("当前来源政策与模拟配置不一致")
    return dict(row)


def _office_inspectors(config: SimulatedContentConfig) -> dict[str, PolicyFormatInspector]:
    arguments: _OfficeArguments = {
        "executable": config.docx_executable,
        "executable_sha256": OFFICE_LIBREOFFICE_SHA256,
        "font_manifest": config.font_manifest,
        "font_manifest_sha256": OFFICE_FONT_MANIFEST_SHA256,
        "sandbox_executable": config.sandbox_executable,
        "sandbox_executable_sha256": OFFICE_SANDBOX_EXECUTABLE_SHA256,
        "sandbox_policy": config.sandbox_policy,
        "sandbox_policy_sha256": OFFICE_SANDBOX_POLICY_SHA256,
        "scratch_directory": config.scratch_directory,
        "policy_id": config.policy_id,
        "policy_version": config.policy_version,
        "max_expanded_bytes": config.max_expanded_bytes,
        "timeout_seconds": config.inspection_timeout_seconds,
    }
    return {
        DOCX_MEDIA_TYPE: SimulatedDocxInspector(**arguments).inspect,
        XLSX_MEDIA_TYPE: SimulatedXlsxInspector(**arguments).inspect,
    }


def create_simulated_content(
    config: SimulatedContentConfig,
    identity_store: PostgresIdentityStore,
    identity_authority: IdentityService,
    runs: RunService,
) -> SimulatedContent:
    if not 1 <= config.lifetime_seconds <= 3600 or config.run_lifetime_seconds < 1:
        raise ValueError("模拟上传期限无效")
    if not config.queue or not config.node_key or config.policy_version < 1:
        raise ValueError("模拟解析发布配置无效")
    _require_current_policy(config)
    uploads = UploadService(
        config.engine,
        config.storage,
        config.bucket,
        config.policy_id,
        config.lifetime_seconds,
        config.public_origin,
        identity_store,
        identity_authority,
    )
    completion = UploadCompletionService(
        uploads,
        runs,
        config.application_id,
        config.manifest_id,
        config.queue,
        config.node_key,
        config.run_lifetime_seconds,
        config.scratch_directory,
        {"text/markdown": inspect_markdown},
        _office_inspectors(config),
    )
    return SimulatedContent(config, uploads, completion)


def register_simulated_source(
    engine: Engine,
    *,
    environment_id: UUID,
    organization_id: UUID,
    principal_id: UUID,
    authority: SimulatedSourceAuthority,
    policy_id: UUID,
    policy_version: int,
    retention_days: int = 30,
    validity: timedelta = timedelta(hours=1),
    source_ref: str = "SIMULATED-content-source",
) -> dict[str, Any]:
    if (
        policy_version < 1
        or retention_days < 1
        or validity <= timedelta()
        or not source_ref.strip()
    ):
        raise ValueError("模拟来源登记参数无效")
    parameters = {
        "environment_id": str(environment_id),
        "organization_id": str(organization_id),
        "source_id": str(authority.source_id),
        "source_version": authority.source_version,
        "source_ref": source_ref,
        "license_ref": str(authority.license_ref),
        "retention_policy_id": str(authority.retention_policy_id),
        "acl_version": authority.acl_version,
        "principal_id": str(principal_id),
        "purpose": authority.purpose,
        "policy_id": str(policy_id),
        "policy_version": policy_version,
        "allowed_media_types": json.dumps(["text/markdown", DOCX_MEDIA_TYPE, XLSX_MEDIA_TYPE]),
        "max_bytes": authority.max_bytes,
        "max_pages": authority.max_pages,
        "retention_days": retention_days,
        "seconds": validity.total_seconds(),
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment_id, true), "
                "set_config('senly.organization_id', :organization_id, true)"
            ),
            parameters,
        )
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {"key": f"content-policy:{environment_id}:{organization_id}:{policy_id}"},
        )
        connection.execute(
            text(
                "INSERT INTO content.source_revision "
                "(environment_id,organization_id,source_id,source_version,source_ref,owner_id,"
                "created_at) VALUES (:environment_id,:organization_id,:source_id,"
                ":source_version,:source_ref,:principal_id,now()) "
                "ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_current "
                "(environment_id,organization_id,source_id,source_version,acl_version,revision,"
                "active) VALUES (:environment_id,:organization_id,:source_id,:source_version,"
                ":acl_version,1,true) ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_license "
                "(environment_id,organization_id,license_ref,source_id,source_version,purpose,"
                "evidence_ref,valid_from,valid_until) VALUES "
                "(:environment_id,:organization_id,:license_ref,:source_id,:source_version,"
                ":purpose,'SIMULATED-FR31-license',now()-interval '1 second',"
                "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        connection.execute(
            text(
                "INSERT INTO content.retention_rule "
                "(environment_id,organization_id,retention_policy_id,purpose,retention_days,"
                "evidence_ref,valid_from,valid_until) VALUES "
                "(:environment_id,:organization_id,:retention_policy_id,:purpose,:retention_days,"
                "'SIMULATED-FR31-retention',now()-interval '1 second',"
                "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_acl "
                "(environment_id,organization_id,source_id,source_version,acl_version,principal_id,"
                "purpose,valid_from,valid_until) VALUES "
                "(:environment_id,:organization_id,:source_id,:source_version,:acl_version,"
                ":principal_id,:purpose,now()-interval '1 second',"
                "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_policy "
                "(environment_id,organization_id,policy_id,version,source_id,source_version,"
                "license_ref,retention_policy_id,acl_version,purpose,allowed_media_types,"
                "max_bytes,max_pages,valid_from,valid_until) VALUES "
                "(:environment_id,:organization_id,:policy_id,:policy_version,:source_id,"
                ":source_version,:license_ref,:retention_policy_id,:acl_version,:purpose,"
                "CAST(:allowed_media_types AS jsonb),:max_bytes,:max_pages,"
                "now()-interval '1 second',now()+make_interval(secs=>:seconds)) "
                "ON CONFLICT DO NOTHING"
            ),
            parameters,
        )
        row = _require_registered_policy(connection, parameters)
        _require_registered_source(connection, parameters)
    allowed = set(row["allowed_media_types"])
    return {
        "environment_id": str(environment_id),
        "organization_id": str(organization_id),
        "policy_id": str(policy_id),
        "policy_version": policy_version,
        "source_id": str(authority.source_id),
        "source_version": authority.source_version,
        "license_ref": str(authority.license_ref),
        "retention_policy_id": str(authority.retention_policy_id),
        "acl_version": authority.acl_version,
        "purpose": authority.purpose,
        "source_ref": source_ref,
        "retention_days": retention_days,
        "allowed_media_types": sorted(allowed),
        "max_bytes": authority.max_bytes,
        "max_pages": authority.max_pages,
        "valid_from": row["valid_from"].isoformat(),
        "valid_until": row["valid_until"].isoformat(),
    }


def _require_registered_row(
    connection: Connection,
    statement: str,
    parameters: dict[str, Any],
    message: str,
) -> Mapping[str, Any]:
    row = connection.execute(text(statement), parameters).mappings().one_or_none()
    if row is None or not row["consistent"]:
        raise ValueError(message)
    return dict(row)


def _require_registered_policy(
    connection: Connection, parameters: dict[str, Any]
) -> Mapping[str, Any]:
    return _require_registered_row(
        connection,
        "SELECT source_id, source_version, license_ref, retention_policy_id, acl_version, "
        "purpose, allowed_media_types, max_bytes, max_pages, valid_from, valid_until, "
        "revoked_at, (revoked_at IS NULL AND valid_from<=now() AND valid_until>now() "
        "AND source_id=CAST(:source_id AS uuid) "
        "AND source_version=:source_version "
        "AND license_ref=CAST(:license_ref AS uuid) "
        "AND retention_policy_id=CAST(:retention_policy_id AS uuid) "
        "AND acl_version=:acl_version AND purpose=:purpose AND max_bytes=:max_bytes "
        "AND max_pages=:max_pages "
        "AND allowed_media_types @> CAST(:allowed_media_types AS jsonb) "
        "AND CAST(:allowed_media_types AS jsonb) @> allowed_media_types) AS consistent "
        "FROM content.source_policy WHERE environment_id=:environment_id "
        "AND organization_id=:organization_id AND policy_id=:policy_id "
        "AND version=:policy_version",
        parameters,
        "已登记的模拟来源政策与当前配置不一致",
    )


def _require_registered_source(connection: Connection, parameters: dict[str, Any]) -> None:
    _require_registered_row(
        connection,
        "SELECT (revoked_at IS NULL AND evidence_ref='SIMULATED-FR31-license' "
        "AND valid_from<=now() AND valid_until>now() "
        "AND purpose=:purpose) AS consistent FROM content.source_license "
        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
        "AND license_ref=CAST(:license_ref AS uuid) "
        "AND source_id=CAST(:source_id AS uuid) AND source_version=:source_version",
        parameters,
        "已登记的模拟来源许可与当前配置不一致",
    )
    _require_registered_row(
        connection,
        "SELECT (revoked_at IS NULL AND evidence_ref='SIMULATED-FR31-retention' "
        "AND retention_days=:retention_days AND valid_from<=now() AND valid_until>now() "
        "AND purpose=:purpose) AS consistent FROM content.retention_rule "
        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
        "AND retention_policy_id=CAST(:retention_policy_id AS uuid) AND purpose=:purpose",
        parameters,
        "已登记的模拟保留规则与当前配置不一致",
    )
    _require_registered_row(
        connection,
        "SELECT (revoked_at IS NULL AND valid_from<=now() AND valid_until>now() "
        "AND purpose=:purpose) AS consistent FROM content.source_acl "
        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
        "AND source_id=CAST(:source_id AS uuid) AND source_version=:source_version "
        "AND acl_version=:acl_version AND principal_id=CAST(:principal_id AS uuid) "
        "AND purpose=:purpose",
        parameters,
        "已登记的模拟来源ACL与当前配置不一致",
    )
    _require_registered_row(
        connection,
        "SELECT (active AND acl_version=:acl_version) AS consistent "
        "FROM content.source_current WHERE environment_id=:environment_id "
        "AND organization_id=:organization_id AND source_id=CAST(:source_id AS uuid) "
        "AND source_version=:source_version",
        parameters,
        "已登记的模拟来源当前版本与当前配置不一致",
    )
    _require_registered_row(
        connection,
        "SELECT (source_ref=:source_ref) AS consistent "
        "FROM content.source_revision WHERE environment_id=:environment_id "
        "AND organization_id=:organization_id AND source_id=CAST(:source_id AS uuid) "
        "AND source_version=:source_version",
        parameters,
        "已登记的模拟来源修订与当前配置不一致",
    )


def read_simulated_source(
    engine: Engine,
    *,
    environment_id: UUID,
    organization_id: UUID,
    principal_id: UUID,
    authority: SimulatedSourceAuthority,
    policy_id: UUID,
    policy_version: int,
    retention_days: int = 30,
    source_ref: str = "SIMULATED-content-source",
) -> dict[str, Any]:
    if policy_version < 1 or retention_days < 1 or not source_ref.strip():
        raise ValueError("模拟来源读取参数无效")
    parameters = {
        "environment_id": str(environment_id),
        "organization_id": str(organization_id),
        "source_id": str(authority.source_id),
        "source_version": authority.source_version,
        "source_ref": source_ref,
        "license_ref": str(authority.license_ref),
        "retention_policy_id": str(authority.retention_policy_id),
        "acl_version": authority.acl_version,
        "principal_id": str(principal_id),
        "purpose": authority.purpose,
        "policy_id": str(policy_id),
        "policy_version": policy_version,
        "allowed_media_types": json.dumps(["text/markdown", DOCX_MEDIA_TYPE, XLSX_MEDIA_TYPE]),
        "max_bytes": authority.max_bytes,
        "max_pages": authority.max_pages,
        "retention_days": retention_days,
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment_id, true), "
                "set_config('senly.organization_id', :organization_id, true)"
            ),
            parameters,
        )
        row = _require_registered_policy(connection, parameters)
        _require_registered_source(connection, parameters)
    return {
        **{name: value for name, value in parameters.items() if name != "principal_id"},
        "allowed_media_types": sorted(row["allowed_media_types"]),
        "valid_from": row["valid_from"].isoformat(),
        "valid_until": row["valid_until"].isoformat(),
    }


def assemble_simulated_content(
    admin_engine: Engine,
    config: SimulatedContentConfig,
    identity_store: PostgresIdentityStore,
    identity_authority: IdentityService,
    *,
    principal_id: UUID,
    document_authority: DocumentAuthority = authorize_parse_document,
    retention_days: int = 30,
    validity: timedelta = timedelta(hours=1),
    schema_directory: Path = PROJECT_ROOT / "design" / "lld",
    schema_registry: SchemaRegistry | None = None,
    restore: bool = False,
) -> tuple[SimulatedContent, dict[str, Any]]:
    if schema_registry is None:
        documents = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(schema_directory.glob("*.schema.json"))
            if path.name != "sample.schema.json"
        ]
        shared = next(
            document
            for document in documents
            if document.get("$id") == "urn:senly:lld:shared:1.0.0"
        )
        registry = SchemaRegistry(
            shared,
            [
                *[document for document in documents if document is not shared],
                PARSE_INPUT_SCHEMA,
            ],
        )
    else:
        registry = schema_registry.for_resource("urn:senly:lld:shared:1.0.0")
    registry.require_schema_references(
        [str(PARSE_INPUT_SCHEMA["$id"]), "urn:senly:lld:runtime:1.0.0#/$defs/StepResult"]
    )
    results = ResultStore(registry, {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"})
    runs = RunService(
        StreamStore(config.engine, results, timedelta(hours=1)),
        simulated_parse_manifest(config.application_id, config.manifest_id, document_authority),
        mode="SIMULATED",
    )
    if restore:
        registration = read_simulated_source(
            admin_engine,
            environment_id=config.environment_id,
            organization_id=config.organization_id,
            principal_id=principal_id,
            authority=config.authority,
            policy_id=config.policy_id,
            policy_version=config.policy_version,
            retention_days=retention_days,
        )
    else:
        registration = register_simulated_source(
            admin_engine,
            environment_id=config.environment_id,
            organization_id=config.organization_id,
            principal_id=principal_id,
            authority=config.authority,
            policy_id=config.policy_id,
            policy_version=config.policy_version,
            retention_days=retention_days,
            validity=validity,
        )
    content = create_simulated_content(config, identity_store, identity_authority, runs)
    return content, registration
