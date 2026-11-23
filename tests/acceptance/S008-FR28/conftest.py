import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.registry import SchemaRegistry
from senly.data.api import install_data
from senly.data.service import DataFailure, seed_reference_data
from senly.governance.audit import AuditStore
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = UUID("11111111-1111-4111-8111-111111111111")
DATA_OWNER = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")

SOURCE_READ = "source_connection.read"
SOURCE_UPDATE = "source_connection.update"
SOURCE_VALIDATE = "source_connection.validate"
SOURCE_QUALITY = "source_connection.update_quality_rule"
SYNC_READ = "data_sync.read"
SYNC_WRITE = "data_sync.write"
LINEAGE_READ = "data_lineage.read"
LINEAGE_EXPORT = "data_lineage.export"
TABLE_READ = "data_table.read"
TABLE_WRITE = "data_table.write"
RECOVERY_READ = "data_recovery.read"
RECOVERY_WRITE = "data_recovery.write"

ALL_GRANTS = {
    SOURCE_READ,
    SOURCE_UPDATE,
    SOURCE_VALIDATE,
    SOURCE_QUALITY,
    SYNC_READ,
    SYNC_WRITE,
    LINEAGE_READ,
    LINEAGE_EXPORT,
    TABLE_READ,
    TABLE_WRITE,
    RECOVERY_READ,
    RECOVERY_WRITE,
}

_schemas: SchemaRegistry | None = None


def schemas() -> SchemaRegistry:
    global _schemas
    if _schemas is None:
        documents = {
            path.name: json.loads(path.read_text())
            for path in (ROOT / "design/lld").glob("*.schema.json")
            if path.name != "sample.schema.json"
        }
        _schemas = SchemaRegistry(
            documents["governance.schema.json"],
            [
                document
                for name, document in documents.items()
                if name != "governance.schema.json"
            ],
        )
    return _schemas


@dataclass
class DataEnvironment:
    engine: Engine
    client: TestClient
    environment_id: UUID
    organization_id: UUID

    def headers(
        self,
        grants: set[str],
        *,
        actor: UUID = EMPLOYEE,
        key: str | None = None,
        version: str | None = None,
    ) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(actor),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        if version is not None:
            result["If-Match"] = '"' + version + '"'
        return result

    def count_audit(self, event_type: str) -> int:
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM governance.audit_event "
                        "WHERE environment_id=:environment AND event_type=:event"
                    ),
                    {
                        "environment": str(self.environment_id),
                        "event": event_type,
                    },
                ).scalar_one()
            )


def build_environment() -> DataEnvironment:
    url = os.environ["SENLY_FR28_DATABASE_URL"]
    engine = create_engine(url, hide_parameters=True)
    environment_id = uuid4()
    organization_id = uuid4()
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment_id,
        organization_id=organization_id,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-FR28-policy",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
    )
    app = FastAPI()

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Any:
        request.state.request_id = uuid4()
        return await call_next(request)

    app.state.request_id = uuid4()

    def authorize(
        request: Request,
        resource: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del credentials
        actor = UUID(request.headers["X-Test-Actor"])
        grants = set(request.headers.get("X-Test-Grants", "").split(","))
        if action not in grants:
            raise DataFailure(403, "DATA_SCOPE_DENIED", "当前主体没有该动作授权")
        checked_at = datetime.now(UTC)
        identity = AuthenticatedIdentity(
            principal_id=actor,
            issuer="urn:senly:simulated",
            subject=str(actor),
            client_id="simulated-web",
            transport="SESSION",
            issued_at=checked_at,
            expires_at=checked_at + timedelta(hours=1),
            token_id=None,
            session_digest=None,
        )
        context = TrustedExecutionContext(
            environment_id=environment_id,
            organization_id=organization_id,
            resource_id=resource,
            action=action,
            purpose="SIMULATED-FR28",
            initiator_id=actor,
            executor_id=actor,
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
            checked_at=checked_at,
        )
        return identity, context

    install_data(
        app,
        engine=engine,
        audit=AuditStore(schemas()),
        policies=SimulatedRetentionPolicySource((policy,)),
        authorize=authorize,
        display_name=lambda principal_id: {
            EMPLOYEE: "SIMULATED员工",
            DATA_OWNER: "SIMULATED数据负责人",
            OTHER: "SIMULATED其他",
        }.get(principal_id, str(principal_id)),
        ensure_tables=False,
    )
    fixture_engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    seed_reference_data(fixture_engine, environment_id, organization_id, actor_id=EMPLOYEE)
    seed_recovery_run(fixture_engine, environment_id, organization_id, actor_id=EMPLOYEE)
    fixture_engine.dispose()
    client = TestClient(app, base_url="https://localhost")
    return DataEnvironment(engine, client, environment_id, organization_id)


def seed_recovery_run(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    values = {
        "environment": str(environment_id),
        "organization": str(organization_id),
        "run": str(uuid4()),
        "initiator": str(actor_id),
        "application": str(uuid4()),
        "manifest": str(uuid4()),
        "client_key": "SIMULATED-FR28-RECOVERY",
        "request_hash": "a" * 64,
        "deadline": now + timedelta(hours=1),
        "purpose": "经营指标同步",
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run(environment_id,organization_id,run_id,"
                "initiator_id,executor_id,application_id,manifest_id,client_key,"
                "request_hash,status,deadline_at,created_at,finished_at,purpose,"
                "business_state,metering_state,audit_state) VALUES(:environment,"
                ":organization,:run,:initiator,:initiator,:application,:manifest,"
                ":client_key,:request_hash,'Failed',:deadline,:now,:now,:purpose,"
                "CAST(:business AS jsonb),'Pending','Pending')"
            ),
            {
                **values,
                "now": now,
                "business": json.dumps({"label": "同步未完成"}),
            },
        )


@pytest.fixture(scope="module")
def data() -> Iterator[DataEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
