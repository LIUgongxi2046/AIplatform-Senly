import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from senly.contracts.registry import SchemaRegistry
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
DEVELOPER = UUID("11111111-1111-4111-8111-111111111111")
GOVERNANCE = UUID("11111111-1111-4111-8111-111111111111")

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
class OntologyEnvironment:
    engine: Engine
    client: TestClient
    environment_id: UUID
    organization_id: UUID

    def headers(self, grants: set[str], *, key: str | None = None) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(DEVELOPER),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result


@dataclass
class AcceptanceEnvironment:
    engine: Engine
    client: TestClient
    environment_id: UUID
    organization_id: UUID

    def headers(self, grants: set[str], *, key: str | None = None) -> dict[str, str]:
        result = {
            "X-Test-Actor": str(GOVERNANCE),
            "X-Test-Grants": ",".join(sorted(grants)),
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result
