import hashlib
import json
import os
import sys
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc.jwk import RSAKey
from senly.contracts.core_models import Kind, PrincipalView
from senly.contracts.registry import SchemaRegistry
from senly.conversation.api import install_conversation
from senly.conversation.schema import ensure_schema as ensure_conversation_schema
from senly.conversation.service import ConversationService
from senly.governance.audit import AuditStore
from senly.identity.models import (
    AccessRequest,
    IdentityRecord,
    ResourceGrant,
    ScopedMembership,
    TrustedExecutionContext,
)
from senly.identity.service import IdentityService
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine, make_url
from starlette.testclient import TestClient

from tests.security.test_request_identity import IdentityEnvironment, create_environment

ROOT = Path(__file__).resolve().parents[3]
PURPOSE = "SIMULATED-FR01"
CHUNKER = "knowledge-chunker-v1"


def database_url() -> URL:
    configured = os.environ.get("SENLY_DATABASE_URL")
    if configured:
        return make_url(configured)
    return URL.create(
        "postgresql+psycopg",
        username="senly_chat_owner",
        database="senly_chat_fr01",
        query={"host": str(ROOT / ".s" / "pg-chat"), "port": "55458"},
    )


@pytest.fixture(scope="session")
def signing_key() -> RSAKey:
    return RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = database_url()
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT current_database()")) == "senly_chat_fr01"
        assert connection.scalar(text("SHOW port")) == "55458"
    ensure_conversation_schema(engine)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def reset_records(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE conversation.reference,conversation.feedback,"
                "conversation.handoff,conversation.command,conversation.message,"
                "conversation.retrieval,conversation.thread CASCADE"
            )
        )
        connection.execute(
            text(
                "TRUNCATE knowledge.chunk,knowledge.index_manifest,"
                "knowledge.document_revision,knowledge.document CASCADE"
            )
        )
        connection.execute(
            text("TRUNCATE governance.audit_event,governance.audit_sequence CASCADE")
        )


def add_grants(
    environment: IdentityEnvironment,
    resources: tuple[UUID, ...],
    actions: tuple[str, ...],
) -> None:
    now = datetime.now(UTC)
    current = environment.identity
    grants = list(current.grants)
    for resource in resources:
        for action in actions:
            grants.append(
                ResourceGrant(
                    environment_id=current.environment_id,
                    organization_id=current.memberships[0].organization_id,
                    resource_id=resource,
                    action=action,
                    purpose=PURPOSE,
                    grant_id=uuid4(),
                    valid_from=now - timedelta(minutes=5),
                    valid_until=now + timedelta(hours=2),
                    revoked_at=None,
                    approval_ref=uuid4(),
                )
            )
    updated = current.model_copy(
        update={
            "grants": tuple(grants),
            "policy_version": str(int(current.policy_version) + 1),
        }
    )
    environment.store.put_identity(updated)
    environment.identity = updated


def receiver_record(environment: IdentityEnvironment) -> IdentityRecord:
    now = datetime.now(UTC)
    original = environment.identity
    organization = original.memberships[0].organization_id
    principal_id = uuid4()
    grants = tuple(
        ResourceGrant(
            environment_id=original.environment_id,
            organization_id=organization,
            resource_id=organization,
            action=action,
            purpose=PURPOSE,
            grant_id=uuid4(),
            valid_from=now - timedelta(minutes=5),
            valid_until=now + timedelta(hours=2),
            revoked_at=None,
            approval_ref=uuid4(),
        )
        for action in ("conversation.read", "conversation.write")
    )
    return IdentityRecord(
        environment_id=original.environment_id,
        issuer=environment.settings.issuer,
        subject="simulation-fr01-receiver",
        principal=PrincipalView(
            principal_id=principal_id,
            kind=Kind.EMPLOYEE,
            display_name="模拟接收岗位",
            status="Active",
        ),
        enabled=True,
        authentication_version="1",
        tokens_valid_after=now - timedelta(days=1),
        allowed_client_ids=(environment.settings.client_id,),
        memberships=(
            ScopedMembership(
                environment_id=original.environment_id,
                organization_id=organization,
                membership_id=uuid4(),
                position_id=uuid4(),
                role_ids=[uuid4()],
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
            ),
        ),
        grants=grants,
        policy_version="1",
        service_ownership=None,
        delegations=(),
    )


def insert_document(engine: Engine, environment: IdentityEnvironment, doc_id: UUID) -> None:
    now = datetime.now(UTC)
    content = (
        "# 第三章 · 经营日报\n"
        "每日营业结束后，门店应核对销售、退货、客流与库存记录。"
        "次日经营日报由运营主管复核，异常事项应明确责任人与处理期限。"
    )
    revision_two = content + "\n资料版本 v3.2，适用于广东运营中心与辖下门店。"
    checksum = hashlib.sha256(revision_two.encode()).hexdigest()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO knowledge.document(environment_id,organization_id,doc_id,scope,"
                "scope_ref,owner_id,owner_name,title,category,department_id,department_label,"
                "classification,folder,tags,status,review_state,parse_state,index_state,"
                "current_revision,published_revision,source_name,source_version,source_locator,"
                "valid_from,valid_until,search_enabled,download_enabled,acl_policy_ref,"
                "license_ref,retention_policy_id,source_id,published_at,created_by,"
                "created_at,updated_at) VALUES "
                "(:environment,:organization,:doc,'ENTERPRISE',:scope_ref,:owner,'周敏',"
                "'门店运营手册','制度与流程',NULL,'广东运营中心','internal','知识集合',"
                "CAST('[\"门店\",\"经营日报\"]' AS jsonb),'Published','Approved','Ready','Ready',"
                "2,2,'门店运营手册','v3.2','第 12 页，第三章',:valid_from,:valid_until,true,true,"
                ":acl,:license,:retention,:source,:now,:owner,:now,:now)"
            ),
            {
                "environment": environment.identity.environment_id,
                "organization": environment.identity.memberships[0].organization_id,
                "doc": doc_id,
                "scope_ref": uuid4(),
                "owner": environment.identity.principal.principal_id,
                "valid_from": now - timedelta(days=30),
                "valid_until": now + timedelta(days=365),
                "acl": uuid4(),
                "license": uuid4(),
                "retention": uuid4(),
                "source": uuid4(),
                "now": now,
            },
        )
        for revision, body in ((1, content), (2, revision_two)):
            connection.execute(
                text(
                    "INSERT INTO knowledge.document_revision(environment_id,organization_id,"
                    "doc_id,revision,title,category,department_id,department_label,classification,"
                    "folder,tags,body,source_name,source_version,source_locator,created_by,"
                    "created_at,reason) VALUES (:environment,:organization,:doc,:revision,"
                    "'门店运营手册','制度与流程',NULL,'广东运营中心','internal','知识集合',"
                    "CAST('[\"门店\",\"经营日报\"]' AS jsonb),:body,'门店运营手册','v3.2',"
                    "'第 12 页，第三章',:owner,:now,'SIMULATED发布')"
                ),
                {
                    "environment": environment.identity.environment_id,
                    "organization": environment.identity.memberships[0].organization_id,
                    "doc": doc_id,
                    "revision": revision,
                    "body": body,
                    "owner": environment.identity.principal.principal_id,
                    "now": now,
                },
            )
        connection.execute(
            text(
                "INSERT INTO knowledge.chunk(environment_id,organization_id,chunk_id,doc_id,"
                "doc_revision,ordinal,section_path,locator,text_content,checksum,parser_version,"
                "chunker_version,created_at) VALUES (:environment,:organization,:chunk,:doc,2,0,"
                "CAST('[\"第三章 · 经营日报\"]' AS jsonb),"
                "CAST(:locator AS jsonb),:body,"
                ":checksum,'markdown-v1',:chunker,:now)"
            ),
            {
                "environment": environment.identity.environment_id,
                "organization": environment.identity.memberships[0].organization_id,
                "chunk": uuid4(),
                "doc": doc_id,
                "locator": '{"line_start":12,"line_end":14}',
                "body": revision_two,
                "checksum": checksum,
                "chunker": CHUNKER,
                "now": now,
            },
        )


@dataclass
class Fr01Environment:
    client: TestClient
    environment: IdentityEnvironment
    engine: Engine
    document_id: UUID
    receiver_id: UUID

    def headers(self) -> dict[str, str]:
        return {
            "Authorization": "Bearer " + self.environment.token(),
            "Idempotency-Key": "SIMULATED-FR01-" + str(uuid4()),
        }

    def receiver_headers(self) -> dict[str, str]:
        return {
            "Authorization": "Bearer "
            + self.environment.token(sub="simulation-fr01-receiver"),
            "Idempotency-Key": "SIMULATED-FR01-receiver-" + str(uuid4()),
        }


@pytest.fixture
def fr01(
    signing_key: RSAKey, engine: Engine
) -> Iterator[Fr01Environment]:
    identity_url = database_url().set(username="senly_c08_identity")
    os.environ["SENLY_IDENTITY_DATABASE_URL"] = identity_url.render_as_string(
        hide_password=False
    )
    generator = cast(
        Generator[IdentityEnvironment, None, None],
        create_environment(signing_key, use_postgres=True),
    )
    environment = next(generator)
    client = environment.client()
    application = cast(FastAPI, client.app)
    identity = cast(IdentityService, application.state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    add_grants(
        environment,
        (organization,),
        ("conversation.read", "conversation.write", "knowledge.read", "knowledge.download"),
    )
    document_id = uuid4()
    insert_document(engine, environment, document_id)
    add_grants(environment, (document_id,), ("knowledge.read", "knowledge.download"))
    receiver = receiver_record(environment)
    environment.store.put_identity(receiver)

    schemas_path = ROOT / "design" / "lld"
    documents = {
        path.name: json.loads(path.read_text())
        for path in schemas_path.glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    schemas = SchemaRegistry(
        documents["governance.schema.json"],
        [document for name, document in documents.items() if name != "governance.schema.json"],
    )
    audit = AuditStore(schemas)

    def placeholder(resource: UUID | None, action: str) -> TrustedExecutionContext:
        raise RuntimeError("安装服务不直接使用请求授权")

    conversation = ConversationService(engine, placeholder, audit)

    def authority(
        request: Request, resource: UUID | None, action: str
    ) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
            if token
            else None
        )
        authenticated = identity.authenticate(request, credentials)
        return identity.authorize(
            authenticated,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization,
                resource_id=organization if resource is None else resource,
                action=action,
                purpose=PURPOSE,
            ),
        )

    install_conversation(application, conversation, authority)
    try:
        yield Fr01Environment(
            client=client,
            environment=environment,
            engine=engine,
            document_id=document_id,
            receiver_id=receiver.principal.principal_id,
        )
    finally:
        client.close()
        generator.close()
