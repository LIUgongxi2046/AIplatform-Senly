from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, cast
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError
from docx import Document
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from senly.content.api import install_completion, install_uploads
from senly.content.completion import PolicyFormatInspector, UploadCompletionService
from senly.content.documents import authorize_parse_document
from senly.content.errors import ContentFailure
from senly.content.inspection import inspect_markdown
from senly.content.office import (
    DOCX_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
    SimulatedDocxInspector,
    SimulatedXlsxInspector,
)
from senly.content.simulation import start_simulated_object_storage
from senly.content.sources import verify_source_authority
from senly.content.uploads import ContentActor, UploadService
from senly.contracts.core_models import (
    CompleteUploadInput,
    CompleteUploadResult,
    CreateUploadInput,
    CreateUploadResult,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, ResourceGrant
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.runtime.results import ResultStore
from senly.runtime.service import RunService, request_digest
from senly.runtime.simulation_parse import (
    PARSE_INPUT_SCHEMA,
    PARSE_NODE_KEY,
    PARSE_QUEUE,
    simulated_parse_manifest,
)
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text

from tests.security.test_request_identity import IdentityEnvironment, environment, signing_key

__all__ = ["environment", "signing_key"]

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


@pytest.fixture
def simulated_storage(tmp_path: Path) -> Iterator[S3Client]:
    root = Path(__file__).resolve().parents[3]
    objects = tmp_path / "objects"
    objects.mkdir()
    with start_simulated_object_storage(objects, root, log_path=tmp_path / "s3rver.log") as server:
        yield server.client


@pytest.mark.parametrize(
    "docx_enabled",
    [
        False,
        pytest.param(
            True,
            marks=pytest.mark.skipif(
                any(
                    name not in os.environ
                    for name in (
                        "SENLY_SIMULATED_DOCX_EXECUTABLE",
                        "SENLY_SIMULATED_DOCX_FONT_MANIFEST",
                        "SENLY_SIMULATED_ENCRYPTED_DOCX",
                        "SENLY_SIMULATED_XLSX",
                        "SENLY_SIMULATED_ENCRYPTED_XLSX",
                    )
                ),
                reason="SIMULATED DOCX渲染服务未配置",
            ),
        ),
    ],
    ids=["markdown", "docx"],
)
def test_create_upload_preserves_policy_authority_and_concurrent_idempotency(
    environment: IdentityEnvironment,
    simulated_storage: S3Client,
    tmp_path: Path,
    docx_enabled: bool,
) -> None:
    admin = create_engine(os.environ["SENLY_CONTENT_ADMIN_URL"], hide_parameters=True)
    database = create_engine(os.environ["SENLY_CONTENT_DATABASE_URL"], hide_parameters=True)
    organization = environment.identity.memberships[0].organization_id
    now = datetime.now(UTC)
    policy_id = uuid4()
    source_id = uuid4()
    license_ref = uuid4()
    retention_id = uuid4()
    application_id, manifest_id, other_application_id = uuid4(), uuid4(), uuid4()
    grant = ResourceGrant(
        environment_id=environment.settings.environment_id,
        organization_id=organization,
        resource_id=organization,
        action="content.create",
        purpose="SIMULATED-FR31",
        grant_id=uuid4(),
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        approval_ref=uuid4(),
    )
    completion_grant = grant.model_copy(update={"grant_id": uuid4(), "action": "content.complete"})
    run_grant = grant.model_copy(
        update={"grant_id": uuid4(), "action": "application.run", "resource_id": application_id}
    )
    other_run_grant = run_grant.model_copy(
        update={"grant_id": uuid4(), "resource_id": other_application_id}
    )
    environment.identity = environment.identity.model_copy(
        update={
            "grants": (
                *environment.identity.grants,
                grant,
                completion_grant,
                run_grant,
                other_run_grant,
            ),
            "policy_version": "2",
        }
    )
    environment.store.put_identity(environment.identity)
    with admin.begin() as connection:
        authority = {
            "environment": environment.settings.environment_id,
            "organization": organization,
            "source": source_id,
            "license": license_ref,
            "retention": retention_id,
            "principal": environment.identity.principal.principal_id,
        }
        connection.execute(
            text(
                "INSERT INTO content.source_revision "
                "(environment_id,organization_id,source_id,source_version,source_ref,owner_id,"
                "created_at) VALUES (:environment,:organization,:source,'1',"
                "'SIMULATED:design/HLD.md',:principal,now())"
            ),
            authority,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_current "
                "(environment_id,organization_id,source_id,source_version,acl_version,revision,"
                "active) VALUES (:environment,:organization,:source,'1',1,1,true)"
            ),
            authority,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_license "
                "(environment_id,organization_id,license_ref,source_id,source_version,purpose,"
                "evidence_ref,valid_from,valid_until) VALUES "
                "(:environment,:organization,:license,:source,'1','SIMULATED-FR31',"
                "'SIMULATED:design/HLD.md',now()-interval '1 minute',now()+interval '1 hour')"
            ),
            authority,
        )
        connection.execute(
            text(
                "INSERT INTO content.retention_rule "
                "(environment_id,organization_id,retention_policy_id,purpose,retention_days,"
                "evidence_ref,valid_from,valid_until) VALUES "
                "(:environment,:organization,:retention,'SIMULATED-FR31',1,"
                "'SIMULATED:FR31',now()-interval '1 minute',now()+interval '1 hour')"
            ),
            authority,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_acl "
                "(environment_id,organization_id,source_id,source_version,acl_version,principal_id,"
                "purpose,valid_from,valid_until) VALUES "
                "(:environment,:organization,:source,'1',1,:principal,'SIMULATED-FR31',"
                "now()-interval '1 minute',now()+interval '1 hour')"
            ),
            authority,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_policy "
                "(environment_id,organization_id,policy_id,version,source_id,source_version,"
                "license_ref,retention_policy_id,acl_version,purpose,allowed_media_types,"
                "max_bytes,max_pages,valid_from,valid_until) VALUES "
                "(:environment,:organization,:policy,1,:source,'1',:license,"
                ":retention,1,'SIMULATED-FR31',CAST(:media_types AS jsonb),100000,10,"
                "now()-interval '1 minute',now()+interval '1 hour')"
            ),
            {
                **authority,
                "policy": policy_id,
                "media_types": json.dumps(["text/markdown", DOCX_MEDIA_TYPE, XLSX_MEDIA_TYPE]),
            },
        )
    client = environment.client()
    identity = cast(IdentityService, cast(FastAPI, client.app).state.identity_service)
    request = Request({"type": "http", "headers": []})

    def entry_actor(action: str, resource_id: UUID) -> ContentActor:
        current = identity.authenticate(
            request,
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
        )
        return ContentActor(
            context=identity.authorize(
                current,
                AccessRequest(
                    environment_id=environment.settings.environment_id,
                    organization_id=organization,
                    resource_id=resource_id,
                    action=action,
                    purpose="SIMULATED-FR31",
                ),
            ),
            authenticated=current,
        )

    context = entry_actor("content.create", organization).context
    with database.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(environment.settings.environment_id),
                "organization": str(organization),
            },
        )
        policy = {
            "source_id": source_id,
            "source_version": "1",
            "acl_version": 1,
            "license_ref": license_ref,
            "retention_policy_id": retention_id,
        }
        verify_source_authority(connection, context, policy)
        for field, value in (
            ("source_id", uuid4()),
            ("source_version", "2"),
            ("acl_version", 2),
            ("license_ref", uuid4()),
            ("retention_policy_id", uuid4()),
        ):
            with pytest.raises(ContentFailure):
                verify_source_authority(connection, context, {**policy, field: value})
        with pytest.raises(ContentFailure, match="来源用途授权"):
            verify_source_authority(
                connection, context.model_copy(update={"initiator_id": uuid4()}), policy
            )
    storage = simulated_storage
    assert isinstance(identity.store, PostgresIdentityStore)
    service = UploadService(
        database,
        storage,
        "senly-fr31-simulated",
        policy_id,
        3600,
        "https://localhost",
        identity.store,
        identity,
    )
    schema_root = Path(__file__).resolve().parents[3] / "design/lld"
    documents = [
        json.loads(path.read_text())
        for path in schema_root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    core = next(
        document for document in documents if document.get("$id") == "urn:senly:lld:core:1.0.0"
    )
    registry = SchemaRegistry(
        core, [*[document for document in documents if document is not core], PARSE_INPUT_SCHEMA]
    )
    shared = next(
        document for document in documents if document.get("$id") == "urn:senly:lld:shared:1.0.0"
    )
    runtime_registry = SchemaRegistry(
        shared,
        [*[document for document in documents if document is not shared], PARSE_INPUT_SCHEMA],
    )
    results = ResultStore(
        runtime_registry, {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"}
    )
    run_service = RunService(
        StreamStore(database, results, timedelta(hours=1)),
        simulated_parse_manifest(application_id, manifest_id, authorize_parse_document),
        mode="SIMULATED",
    )
    policy_inspectors: dict[str, PolicyFormatInspector] = {}
    if docx_enabled:
        inspector = SimulatedDocxInspector(
            Path(os.environ["SENLY_SIMULATED_DOCX_EXECUTABLE"]),
            os.environ.get(
                "SENLY_SIMULATED_DOCX_EXECUTABLE_SHA256",
                "0a2b73a4c4b1a73a855112a1099064c55b96a3fb223a889573126e4569da0f6a",
            ),
            Path(os.environ["SENLY_SIMULATED_DOCX_FONT_MANIFEST"]),
            "632c31bfc173f127d7fbff665e9ea9fc937cb4e88818ce02534fe7f872934609",
            Path("/usr/bin/sandbox-exec"),
            "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08",
            Path(__file__).resolve().parents[3] / "deploy/office-network.sb",
            "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08",
            tmp_path,
            policy_id,
            1,
            10_000_000,
            90,
        )
        policy_inspectors[DOCX_MEDIA_TYPE] = inspector.inspect
        spreadsheet_inspector = SimulatedXlsxInspector(
            Path(os.environ["SENLY_SIMULATED_DOCX_EXECUTABLE"]),
            os.environ.get(
                "SENLY_SIMULATED_DOCX_EXECUTABLE_SHA256",
                "0a2b73a4c4b1a73a855112a1099064c55b96a3fb223a889573126e4569da0f6a",
            ),
            Path(os.environ["SENLY_SIMULATED_DOCX_FONT_MANIFEST"]),
            "632c31bfc173f127d7fbff665e9ea9fc937cb4e88818ce02534fe7f872934609",
            Path("/usr/bin/sandbox-exec"),
            "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08",
            Path(__file__).resolve().parents[3] / "deploy/office-network.sb",
            "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08",
            tmp_path,
            policy_id,
            1,
            10_000_000,
            90,
        )
        policy_inspectors[XLSX_MEDIA_TYPE] = spreadsheet_inspector.inspect
    completion = UploadCompletionService(
        service,
        run_service,
        application_id,
        manifest_id,
        PARSE_QUEUE,
        PARSE_NODE_KEY,
        3600,
        tmp_path,
        {"text/markdown": inspect_markdown},
        policy_inspectors,
    )

    def authorize_run() -> ContentActor:
        return entry_actor("application.run", application_id)

    def authorize_completion() -> ContentActor:
        return entry_actor("content.complete", organization)

    def authorize(request: Request, action: str) -> ContentActor:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
        current = identity.authenticate(request, credentials)
        request.state.senly_authenticated_identity = current
        return ContentActor(
            context=identity.authorize(
                current,
                AccessRequest(
                    environment_id=environment.settings.environment_id,
                    organization_id=organization,
                    resource_id=organization,
                    action=action,
                    purpose="SIMULATED-FR31",
                ),
            ),
            authenticated=current,
        )

    install_uploads(cast(FastAPI, client.app), service, registry, authorize, tmp_path)

    def authorize_request_run(request: Request) -> ContentActor:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
        current = identity.authenticate(request, credentials)
        request.state.senly_authenticated_identity = current
        return ContentActor(
            context=identity.authorize(
                current,
                AccessRequest(
                    environment_id=environment.settings.environment_id,
                    organization_id=organization,
                    resource_id=application_id,
                    action="application.run",
                    purpose="SIMULATED-FR31",
                ),
            ),
            authenticated=current,
        )

    install_completion(
        cast(FastAPI, client.app), completion, registry, authorize, authorize_request_run
    )
    source = (Path(__file__).resolve().parents[3] / "design/HLD.md").read_bytes()
    body = CreateUploadInput(
        name="HLD.md",
        media_type="text/markdown",
        size=str(len(source)),
        checksum=hashlib.sha256(source).hexdigest(),
        purpose="SIMULATED-FR31",
    )

    def send(_index: int) -> CreateUploadResult:
        return service.create(entry_actor("content.create", organization), body, "same-request")

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(send, range(2)))
    assert results[0].upload_id == results[1].upload_id
    assert results[0].expires_at == results[1].expires_at
    assert str(results[0].write_url).startswith("https://")
    assert (
        service.inspect_upload(
            entry_actor("content.complete", organization),
            results[0].upload_id,
            "content.complete",
            True,
        )["status"]
        == "Open"
    )
    with pytest.raises(ContentFailure, match="上传授权"):
        service.inspect_write(entry_actor("content.complete", organization), results[0].upload_id)
    with pytest.raises(ContentFailure, match="不同输入"):
        service.create(
            entry_actor("content.create", organization),
            body.model_copy(update={"name": "other.md"}),
            "same-request",
        )
    with pytest.raises(ContentFailure, match="文件类型或大小"):
        service.create(
            entry_actor("content.create", organization),
            body.model_copy(update={"size": "100001"}),
            "oversize",
        )
    scoped = entry_actor("content.create", organization)
    with pytest.raises(ContentFailure):
        service.create(
            ContentActor(
                context=scoped.context.model_copy(update={"organization_id": uuid4()}),
                authenticated=scoped.authenticated,
            ),
            body,
            "wrong-scope",
        )

    def auth_headers() -> dict[str, str]:
        return {"Authorization": "Bearer " + environment.token(), "Idempotency-Key": "api-request"}

    created = client.post(
        "/api/v1/uploads", json=body.model_dump(mode="json"), headers=auth_headers()
    )
    assert created.status_code == 201
    upload_id = created.json()["upload_id"]
    corrupt = client.put(
        "/api/v1/uploads/" + upload_id + "/content",
        content=source[:-1] + b"?",
        headers={**auth_headers(), "Content-Type": "text/markdown"},
    )
    assert corrupt.status_code == 422
    written = client.put(
        "/api/v1/uploads/" + upload_id + "/content",
        content=source,
        headers={**auth_headers(), "Content-Type": "text/markdown"},
    )
    assert written.status_code == 204
    repeated = client.put(
        "/api/v1/uploads/" + upload_id + "/content",
        content=source,
        headers={**auth_headers(), "Content-Type": "text/markdown"},
    )
    assert repeated.status_code == 204
    listed = storage.list_objects_v2(Bucket="senly-fr31-simulated")
    assert listed["KeyCount"] == 1
    with admin.connect() as connection:
        object_key = connection.scalar(
            text("SELECT object_key FROM content.upload_write WHERE upload_id=:upload"),
            {"upload": upload_id},
        )
    assert object_key is not None
    assert storage.head_object(Bucket="senly-fr31-simulated", Key=object_key)[
        "ContentLength"
    ] == len(source)
    assert (
        storage.get_object(Bucket="senly-fr31-simulated", Key=object_key)["Body"].read() == source
    )
    recovery_headers = {**auth_headers(), "Idempotency-Key": "recovery-request"}
    recovery = client.post(
        "/api/v1/uploads", json=body.model_dump(mode="json"), headers=recovery_headers
    )
    assert recovery.status_code == 201
    recovery_id = recovery.json()["upload_id"]
    with admin.begin() as connection:
        original_key = connection.scalar(
            text("SELECT object_key FROM content.upload_session WHERE upload_id=:upload"),
            {"upload": recovery_id},
        )
        assert original_key is not None
        original_key = original_key + "/" + str(uuid4())
        connection.execute(
            text(
                "INSERT INTO content.upload_write "
                "(environment_id,organization_id,upload_id,object_key,checksum,size_bytes,"
                "created_at,status) VALUES (:environment,:organization,:upload,:object_key,"
                ":checksum,:size,now(),'Sending')"
            ),
            {
                "environment": environment.settings.environment_id,
                "organization": organization,
                "upload": recovery_id,
                "object_key": original_key,
                "checksum": body.checksum,
                "size": len(source),
            },
        )
    storage.put_object(
        Bucket="senly-fr31-simulated", Key=original_key, Body=source, ContentType="text/markdown"
    )
    recovered = client.post("/api/v1/uploads/" + recovery_id + "/reconcile", headers=auth_headers())
    assert recovered.status_code == 204
    with admin.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT status FROM content.upload_write WHERE upload_id=:upload"),
                {"upload": recovery_id},
            )
            == "Stored"
        )
    assert storage.list_objects_v2(Bucket="senly-fr31-simulated")["KeyCount"] == 2

    def complete(_index: int) -> CompleteUploadResult:
        return completion.complete(
            entry_actor("content.complete", organization),
            UUID(upload_id),
            CompleteUploadInput(checksum=body.checksum),
            "complete-request",
            authorize_completion,
            authorize_run,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        completed, repeated_completion = executor.map(complete, range(2))
    assert repeated_completion == completed
    completed_http = client.post(
        "/api/v1/uploads/" + upload_id + "/complete",
        json={"checksum": body.checksum},
        headers={**auth_headers(), "Idempotency-Key": "complete-request"},
    )
    assert completed_http.status_code == 202
    assert completed_http.json() == completed.model_dump(mode="json")

    from senly.assets.definitions import package_file
    from senly.content.documents import verify_skill_document
    from senly.contracts.asset_models import ContextProfileDefinition

    from tests.acceptance.asset_support import context_definition
    from tests.integration.content.skill_attachment_support import assert_published_skill_attachment

    document_id = completed.document_id
    file_grant = grant.model_copy(update={
        "grant_id": uuid4(), "resource_id": document_id, "action": "asset_content.read",
    })
    environment.identity = environment.identity.model_copy(update={
        "grants": (*environment.identity.grants, file_grant),
        "policy_version": str(int(environment.identity.policy_version) + 1),
    })
    environment.store.put_identity(environment.identity)
    descriptor = package_file(
        path="references/source.md", resource_id=document_id,
        resource_version=completed.version, media_type="text/markdown",
        content=source.decode(), license_ref=license_ref,
    )
    profile = ContextProfileDefinition.model_validate({
        **context_definition(), "purpose": file_grant.purpose,
        "resource_versions": [{"resource_id": str(document_id), "version": completed.version}],
        "source_use_policy_ref": str(policy_id), "retention_policy_id": str(retention_id),
    })

    def verify_attachment(role: str) -> None:
        consumer = create_engine(admin.url.set(username=role), hide_parameters=True)
        try:
            with consumer.begin() as connection:
                context = entry_actor("asset_content.read", document_id).context
                connection.execute(text("""
                    SELECT set_config('senly.environment_id', :environment, true),
                           set_config('senly.organization_id', :organization, true)
                """), {
                    "environment": str(context.environment_id), "organization": str(organization),
                })
                verify_skill_document(connection, context, profile, descriptor)
                with pytest.raises(ContentFailure, match="核验"):
                    verify_skill_document(connection, context, profile, descriptor.model_copy(
                        update={"checksum": "0" * 64},
                    ))
        finally:
            consumer.dispose()

    verify_attachment("senly_fr07_gateway")
    verify_attachment("senly_fr31_assets")
    assert_published_skill_attachment(
        environment, admin, profile, descriptor, source_id, storage, "senly-fr31-simulated",
    )

    def authorize_other_run() -> ContentActor:
        return entry_actor("application.run", other_application_id)

    with pytest.raises(ContentFailure, match="解析应用授权"):
        completion.complete(
            entry_actor("content.complete", organization),
            UUID(upload_id),
            CompleteUploadInput(checksum=body.checksum),
            "complete-request",
            authorize_completion,
            authorize_other_run,
        )
    conflicting_completion = client.post(
        "/api/v1/uploads/" + upload_id + "/complete",
        json={"checksum": "0" * 64},
        headers={**auth_headers(), "Idempotency-Key": "complete-request"},
    )
    assert conflicting_completion.status_code == 409
    with admin.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM knowledge.document_version WHERE doc_id=:document"),
                {"document": completed.document_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.job WHERE job_id=:job"),
                {"job": completed.job_id},
            )
            == 1
        )
        assert connection.scalar(text("SELECT count(*) FROM runtime.outbox")) > 0
    assert storage.list_objects_v2(Bucket="senly-fr31-simulated")["KeyCount"] == 3
    if docx_enabled:
        document = Document()
        document.add_paragraph("SIMULATED authorized document")
        buffer = BytesIO()
        document.save(buffer)
        document_bytes = buffer.getvalue()
        document_body = CreateUploadInput(
            name="SIMULATED.docx",
            media_type=DOCX_MEDIA_TYPE,
            size=str(len(document_bytes)),
            checksum=hashlib.sha256(document_bytes).hexdigest(),
            purpose="SIMULATED-FR31",
        )
        document_headers = {**auth_headers(), "Idempotency-Key": "docx-create"}
        created_document = client.post(
            "/api/v1/uploads", json=document_body.model_dump(mode="json"), headers=document_headers
        )
        assert created_document.status_code == 201
        document_upload = created_document.json()["upload_id"]
        written_document = client.put(
            "/api/v1/uploads/" + document_upload + "/content",
            content=document_bytes,
            headers={**auth_headers(), "Content-Type": DOCX_MEDIA_TYPE},
        )
        assert written_document.status_code == 204
        completed_document = client.post(
            "/api/v1/uploads/" + document_upload + "/complete",
            json={"checksum": document_body.checksum},
            headers={**auth_headers(), "Idempotency-Key": "docx-complete"},
        )
        assert completed_document.status_code == 202
        with admin.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM knowledge.document_version WHERE doc_id=:document"),
                    {"document": completed_document.json()["document_id"]},
                )
                == 1
            )
        encrypted_bytes = Path(os.environ["SENLY_SIMULATED_ENCRYPTED_DOCX"]).read_bytes()
        encrypted_body = CreateUploadInput(
            name="SIMULATED-encrypted.docx",
            media_type=DOCX_MEDIA_TYPE,
            size=str(len(encrypted_bytes)),
            checksum=hashlib.sha256(encrypted_bytes).hexdigest(),
            purpose="SIMULATED-FR31",
        )
        encrypted_create = client.post(
            "/api/v1/uploads",
            json=encrypted_body.model_dump(mode="json"),
            headers={**auth_headers(), "Idempotency-Key": "encrypted-create"},
        )
        assert encrypted_create.status_code == 201
        encrypted_upload = encrypted_create.json()["upload_id"]
        encrypted_write = client.put(
            "/api/v1/uploads/" + encrypted_upload + "/content",
            content=encrypted_bytes,
            headers={**auth_headers(), "Content-Type": DOCX_MEDIA_TYPE},
        )
        assert encrypted_write.status_code == 204
        encrypted_complete = client.post(
            "/api/v1/uploads/" + encrypted_upload + "/complete",
            json={"checksum": encrypted_body.checksum},
            headers={**auth_headers(), "Idempotency-Key": "encrypted-complete"},
        )
        assert encrypted_complete.status_code == 422
        assert encrypted_complete.json()["code"] == "CONTENT_ENCRYPTED"
        for name, expected_status in (
            ("SENLY_SIMULATED_XLSX", 202),
            ("SENLY_SIMULATED_ENCRYPTED_XLSX", 422),
        ):
            workbook_bytes = Path(os.environ[name]).read_bytes()
            workbook_body = CreateUploadInput(
                name="SIMULATED.xlsx",
                media_type=XLSX_MEDIA_TYPE,
                size=str(len(workbook_bytes)),
                checksum=hashlib.sha256(workbook_bytes).hexdigest(),
                purpose="SIMULATED-FR31",
            )
            workbook_create = client.post(
                "/api/v1/uploads",
                json=workbook_body.model_dump(mode="json"),
                headers={**auth_headers(), "Idempotency-Key": name + "-create"},
            )
            assert workbook_create.status_code == 201
            workbook_upload = workbook_create.json()["upload_id"]
            workbook_write = client.put(
                "/api/v1/uploads/" + workbook_upload + "/content",
                content=workbook_bytes,
                headers={**auth_headers(), "Content-Type": XLSX_MEDIA_TYPE},
            )
            assert workbook_write.status_code == 204
            workbook_complete = client.post(
                "/api/v1/uploads/" + workbook_upload + "/complete",
                json={"checksum": workbook_body.checksum},
                headers={**auth_headers(), "Idempotency-Key": name + "-complete"},
            )
            assert workbook_complete.status_code == expected_status, workbook_complete.text
            if expected_status == 422:
                assert workbook_complete.json()["code"] == "CONTENT_ENCRYPTED"

    def prepare_original_query(suffix: bytes, key: str) -> tuple[UUID, bytes, str, str]:
        content = source + suffix
        checksum = hashlib.sha256(content).hexdigest()
        input_body = CreateUploadInput(
            name="HLD-recovery.md",
            media_type="text/markdown",
            size=str(len(content)),
            checksum=checksum,
            purpose="SIMULATED-FR31",
        )
        created_recovery = client.post(
            "/api/v1/uploads",
            json=input_body.model_dump(mode="json"),
            headers={**auth_headers(), "Idempotency-Key": key + "-create"},
        )
        assert created_recovery.status_code == 201
        recovery_upload = UUID(created_recovery.json()["upload_id"])
        stored_recovery = client.put(
            f"/api/v1/uploads/{recovery_upload}/content",
            content=content,
            headers={**auth_headers(), "Content-Type": "text/markdown"},
        )
        assert stored_recovery.status_code == 204
        object_id, document_id = uuid4(), uuid4()
        target = f"original/{environment.settings.environment_id}/{organization}/{object_id}"
        with admin.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO content.promotion(environment_id,organization_id,upload_id,"
                    "object_id,document_id,object_key,status,created_at) VALUES "
                    "(:environment,:organization,:upload,:object,:document,:target,'Sending',now())"
                ),
                {
                    **authority,
                    "upload": recovery_upload,
                    "object": object_id,
                    "document": document_id,
                    "target": target,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO content.command(environment_id,organization_id,principal_id,"
                    "operation,idempotency_key,request_digest,upload_id,created_at) VALUES "
                    "(:environment,:organization,:principal,'content.complete',:key,:digest,"
                    ":upload,now())"
                ),
                {
                    **authority,
                    "upload": recovery_upload,
                    "key": key,
                    "digest": request_digest(
                        {"upload_id": str(recovery_upload), "checksum": checksum}
                    ),
                },
            )
        return recovery_upload, content, checksum, target

    unknown_upload, unknown_content, unknown_checksum, unknown_target = prepare_original_query(
        b"\n", "unknown-complete"
    )
    object_count = storage.list_objects_v2(Bucket="senly-fr31-simulated")["KeyCount"]
    with pytest.raises(ClientError):
        completion.complete(
            entry_actor("content.complete", organization),
            unknown_upload,
            CompleteUploadInput(checksum=unknown_checksum),
            "unknown-complete",
            authorize_completion,
            authorize_run,
        )
    assert storage.list_objects_v2(Bucket="senly-fr31-simulated")["KeyCount"] == object_count
    storage.put_object(
        Bucket="senly-fr31-simulated",
        Key=unknown_target,
        Body=unknown_content,
        ContentType="text/markdown",
    )
    recovered_completion = completion.complete(
        entry_actor("content.complete", organization),
        unknown_upload,
        CompleteUploadInput(checksum=unknown_checksum),
        "unknown-complete",
        authorize_completion,
        authorize_run,
    )
    assert recovered_completion.version == "1"
    assert storage.list_objects_v2(Bucket="senly-fr31-simulated")["KeyCount"] == object_count + 1
    denied_upload, denied_content, denied_checksum, denied_target = prepare_original_query(
        b"\n\n", "revoked-run"
    )
    storage.put_object(
        Bucket="senly-fr31-simulated",
        Key=denied_target,
        Body=denied_content,
        ContentType="text/markdown",
    )
    environment.identity = environment.identity.model_copy(
        update={
            "grants": tuple(
                item for item in environment.identity.grants if item.grant_id != run_grant.grant_id
            ),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    with pytest.raises(IdentityFailure):
        completion.complete(
            entry_actor("content.complete", organization),
            denied_upload,
            CompleteUploadInput(checksum=denied_checksum),
            "revoked-run",
            authorize_completion,
            authorize_run,
        )
    with admin.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT status FROM content.promotion WHERE upload_id=:upload"),
                {"upload": denied_upload},
            )
            == "Sending"
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM knowledge.document_version d "
                    "JOIN content.promotion p ON d.doc_id=p.document_id WHERE p.upload_id=:upload"
                ),
                {"upload": denied_upload},
            )
            == 0
        )
    environment.identity = environment.identity.model_copy(
        update={
            "grants": (*environment.identity.grants, run_grant),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    restored = completion.complete(
        entry_actor("content.complete", organization),
        denied_upload,
        CompleteUploadInput(checksum=denied_checksum),
        "revoked-run",
        authorize_completion,
        authorize_run,
    )
    assert restored.version == "1"
    with admin.begin() as connection:
        connection.execute(
            text(
                "UPDATE content.source_current SET active=false,revision=revision+1 "
                "WHERE source_id=:source"
            ),
            {"source": source_id},
        )
    with pytest.raises(ContentFailure, match="来源版本"):
        service.inspect_write(entry_actor("content.create", organization), results[0].upload_id)
    with admin.begin() as connection:
        connection.execute(
            text(
                "UPDATE content.source_current SET active=true,revision=revision+1 "
                "WHERE source_id=:source"
            ),
            {"source": source_id},
        )
        connection.execute(
            text("UPDATE content.source_acl SET revoked_at=now() WHERE source_id=:source"),
            {"source": source_id},
        )
    with pytest.raises(ContentFailure, match="来源用途授权"):
        service.inspect_write(entry_actor("content.create", organization), results[0].upload_id)
    with pytest.raises(ContentFailure, match="来源用途授权"):
        verify_attachment("senly_fr07_gateway")
    with pytest.raises(ContentFailure, match="来源用途授权"):
        completion.complete(
            entry_actor("content.complete", organization),
            UUID(upload_id),
            CompleteUploadInput(checksum=body.checksum),
            "complete-request",
            authorize_completion,
            authorize_run,
        )
    environment.identity = environment.identity.model_copy(
        update={
            "grants": tuple(
                item for item in environment.identity.grants if item.grant_id != grant.grant_id
            ),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    denied = client.post(
        "/api/v1/uploads", json=body.model_dump(mode="json"), headers=auth_headers()
    )
    assert denied.status_code == 403
    denied_write = client.put(
        "/api/v1/uploads/" + upload_id + "/content",
        content=source,
        headers={**auth_headers(), "Content-Type": "text/markdown"},
    )
    assert denied_write.status_code == 403
    environment.identity = environment.identity.model_copy(
        update={
            "grants": (*environment.identity.grants, grant),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    with admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO content.source_policy "
                "(environment_id,organization_id,policy_id,version,source_id,source_version,"
                "license_ref,retention_policy_id,acl_version,purpose,allowed_media_types,"
                "max_bytes,max_pages,valid_from,valid_until) "
                "SELECT environment_id,organization_id,policy_id,2,source_id,source_version,"
                "license_ref,retention_policy_id,acl_version,'SIMULATED-OTHER',allowed_media_types,"
                "max_bytes,max_pages,valid_from,valid_until FROM content.source_policy "
                "WHERE policy_id=:policy AND version=1"
            ),
            {"policy": policy_id},
        )
    with pytest.raises(ContentFailure, match="来源政策"):
        service.create(entry_actor("content.create", organization), body, "new-policy")
    with pytest.raises(ContentFailure, match="来源政策未通过核验"):
        verify_attachment("senly_fr07_gateway")
    with admin.begin() as connection:
        connection.execute(
            text("UPDATE content.source_policy SET revoked_at=now() WHERE policy_id=:policy"),
            {"policy": policy_id},
        )
    with pytest.raises(ContentFailure, match="来源政策"):
        service.create(entry_actor("content.create", organization), body, "same-request")
    client.close()
    database.dispose()
    admin.dispose()
