import json
import os
import sys
from collections.abc import Awaitable, Callable, Iterator
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request, Response
from pydantic import SecretStr
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.knowledge.api import install_knowledge
from senly.knowledge.service import KnowledgeService
from senly.runtime.cursors import CursorCodec
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[3]))

ENVIRONMENT_ID = UUID("10000000-0000-4000-8000-000000000001")
ORGANIZATION_ID = UUID("20000000-0000-4000-8000-000000000001")
PRINCIPALS = {
    "employee": UUID("30000000-0000-4000-8000-000000000001"),
    "reviewer": UUID("30000000-0000-4000-8000-000000000002"),
    "admin": UUID("30000000-0000-4000-8000-000000000003"),
}
CAPABILITIES = {
    "employee": frozenset({"knowledge.read", "knowledge.write"}),
    "reviewer": frozenset({"knowledge.read", "knowledge.review"}),
    "admin": frozenset(
        {
            "knowledge.read",
            "knowledge.write",
            "knowledge.review",
            "knowledge.publish",
            "knowledge.sensitive.read",
        }
    ),
}
current_capabilities: ContextVar[frozenset[str]] = ContextVar(
    "fr08_capabilities", default=frozenset()
)


@pytest.fixture(scope="session")
def knowledge_engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_FR08_DATABASE_URL"], hide_parameters=True)
    with database.connect() as connection:
        role = connection.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one()
        assert not any(role)
    yield database
    database.dispose()


@pytest.fixture(scope="session")
def knowledge_schemas() -> SchemaRegistry:
    root = Path(__file__).resolve().parents[3] / "design/lld"
    names = (
        "shared",
        "tools",
        "core",
        "native",
        "runtime",
        "cases",
        "opportunities",
        "assets",
        "catalog",
        "knowledge",
        "capabilities",
        "data",
        "personal",
        "quality",
        "governance",
        "value",
        "identity",
        "metering",
    )
    documents = {name: json.loads((root / (name + ".schema.json")).read_text()) for name in names}
    return SchemaRegistry(
        documents["catalog"],
        [document for name, document in documents.items() if name != "catalog"],
    )


@pytest.fixture
def knowledge_client(
    knowledge_engine: Engine, knowledge_schemas: SchemaRegistry
) -> Iterator[TestClient]:
    reset_url = os.environ.get("SENLY_FR08_FIXTURE_ADMIN_URL")
    fixture_engine = (
        create_engine(reset_url, hide_parameters=True) if reset_url else knowledge_engine
    )
    with fixture_engine.begin() as connection:
        if connection.scalar(text("SELECT current_database()")) != knowledge_engine.url.database:
            raise ValueError("测试数据初始化与业务连接的数据库不一致")
        connection.execute(
            text(
                "TRUNCATE knowledge.document, knowledge.document_revision, knowledge.submission, "
                "knowledge.review, knowledge.submission_event, knowledge.chunk, "
                "knowledge.index_manifest, knowledge.import_record, knowledge.parse_task, "
                "knowledge.pipeline, knowledge.compilation, knowledge.favorite, "
                "knowledge.version_conflict, knowledge.command, knowledge.consumer_receipt, "
                "knowledge.tombstone, knowledge.reference_record, governance.audit_event, "
                "governance.audit_sequence CASCADE"
            )
        )
    if fixture_engine is not knowledge_engine:
        fixture_engine.dispose()
    audit = AuditStore(knowledge_schemas)
    application = FastAPI()

    @application.middleware("http")
    async def request_identity(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4()
        return await call_next(request)

    def authorize(request: Request, action: str) -> TrustedExecutionContext:
        name = request.headers.get("X-Senly-Test-Identity", "employee")
        if name not in PRINCIPALS:
            raise AssertionError("未登记测试身份")
        capabilities = CAPABILITIES[name]
        current_capabilities.set(capabilities)
        now = datetime.now(UTC)
        return TrustedExecutionContext(
            environment_id=ENVIRONMENT_ID,
            organization_id=ORGANIZATION_ID,
            resource_id=uuid4(),
            action=action,
            purpose="SIMULATED-FR08",
            initiator_id=PRINCIPALS[name],
            executor_id=PRINCIPALS[name],
            department_id=None,
            responsible_employee_id=None,
            cost_center_id=None,
            budget_scope_id=None,
            delegation_id=None,
            delegation_approval_ref=None,
            grant_id=uuid4(),
            approval_ref=uuid4(),
            policy_version="1",
            initiator_policy_version="1",
            checked_at=now,
        )

    service = KnowledgeService(
        knowledge_engine,
        lambda: authorize(_request(), "knowledge.read"),
        audit,
        lambda: current_capabilities.get(),
    )
    install_knowledge(application, service, authorize, CursorCodec(SecretStr(uuid4().hex), 3600))
    client = TestClient(application, base_url="https://localhost")
    yield client
    client.close()


def _request() -> Request:
    return Request({"type": "http", "headers": [], "method": "GET", "path": "/"})


def headers(
    identity: str = "employee", key: str | None = None, capabilities: frozenset[str] | None = None
) -> dict[str, str]:
    result = {"X-Senly-Test-Identity": identity}
    if key is not None:
        result["Idempotency-Key"] = key
    if capabilities is not None:
        result["X-Senly-Test-Capabilities"] = ",".join(sorted(capabilities))
    return result
