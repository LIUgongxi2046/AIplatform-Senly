import hashlib
from pathlib import Path

import pytest
from senly.contracts.publication import ContractBundle
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = (
    ("shared", "JSON_SCHEMA", "design/lld/shared.schema.json"),
    ("tools", "JSON_SCHEMA", "design/lld/tools.schema.json"),
    ("core", "JSON_SCHEMA", "design/lld/core.schema.json"),
    ("native", "JSON_SCHEMA", "design/lld/native.schema.json"),
    ("runtime", "JSON_SCHEMA", "design/lld/runtime.schema.json"),
    ("cases", "JSON_SCHEMA", "design/lld/cases.schema.json"),
    ("opportunities", "JSON_SCHEMA", "design/lld/opportunities.schema.json"),
    ("assets", "JSON_SCHEMA", "design/lld/assets.schema.json"),
    ("catalog", "JSON_SCHEMA", "design/lld/catalog.schema.json"),
    ("knowledge", "JSON_SCHEMA", "design/lld/knowledge.schema.json"),
    ("capabilities", "JSON_SCHEMA", "design/lld/capabilities.schema.json"),
    ("data", "JSON_SCHEMA", "design/lld/data.schema.json"),
    ("personal", "JSON_SCHEMA", "design/lld/personal.schema.json"),
    ("quality", "JSON_SCHEMA", "design/lld/quality.schema.json"),
    ("governance", "JSON_SCHEMA", "design/lld/governance.schema.json"),
    (
        "governance-upgrade-v1.8.0",
        "JSON_SCHEMA",
        "design/lld/governance-upgrade-v1.8.0.schema.json",
    ),
    ("value", "JSON_SCHEMA", "design/lld/value.schema.json"),
    ("identity", "JSON_SCHEMA", "design/lld/identity.schema.json"),
    ("metering", "JSON_SCHEMA", "design/lld/metering.schema.json"),
    ("model-export", "JSON_SCHEMA", "design/lld/model-export.schema.json"),
    ("sample", "JSON_SCHEMA", "design/lld/sample.schema.json"),
    ("tool-catalog", "TOOL_CATALOG", "design/lld/tool-catalog.json"),
    ("runs", "OPENAPI", "services/platform/openapi/runs.openapi.json"),
    ("core-api", "OPENAPI", "services/platform/openapi/core.openapi.json"),
    ("cases-api", "RESOURCE_API", "services/platform/openapi/cases.resources.json"),
    ("opportunities-api", "RESOURCE_API", "services/platform/openapi/opportunities.resources.json"),
    ("assets-api", "RESOURCE_API", "services/platform/openapi/assets.resources.json"),
    ("catalog-api", "RESOURCE_API", "services/platform/openapi/catalog.resources.json"),
    ("knowledge-api", "RESOURCE_API", "services/platform/openapi/knowledge.resources.json"),
    ("capabilities-api", "RESOURCE_API", "services/platform/openapi/capabilities.resources.json"),
    ("data-api", "RESOURCE_API", "services/platform/openapi/data.resources.json"),
    ("sync-batches-api", "RESOURCE_API", "services/platform/openapi/sync-batches.resources.json"),
    ("personal-api", "RESOURCE_API", "services/platform/openapi/personal.resources.json"),
    (
        "personal-tasks-api",
        "RESOURCE_API",
        "services/platform/openapi/personal-tasks.resources.json",
    ),
    ("quality-api", "RESOURCE_API", "services/platform/openapi/quality.resources.json"),
    ("governance-api", "RESOURCE_API", "services/platform/openapi/governance.resources.json"),
    ("value-api", "RESOURCE_API", "services/platform/openapi/value.resources.json"),
    ("fleet-api", "RESOURCE_API", "services/platform/openapi/fleet.resources.json"),
    ("identity-api", "RESOURCE_API", "services/platform/openapi/identity.resources.json"),
    ("metering-api", "RESOURCE_API", "services/platform/openapi/metering.resources.json"),
)


@pytest.fixture
def contract_bundle() -> ContractBundle:
    return ContractBundle.model_validate(
        {
            "schema_version": "1.0.0",
            "artifacts": [
                {
                    "artifact_id": identifier,
                    "kind": kind,
                    "path": path,
                    "sha256": hashlib.sha256((ROOT / path).read_bytes()).hexdigest(),
                    **(
                        {
                            "generated_sha256": ResourceApi.model_validate_json(
                                (ROOT / path).read_text()
                            ).openapi_digest()
                        }
                        if kind == "RESOURCE_API"
                        else {}
                    ),
                }
                for identifier, kind, path in ARTIFACTS
            ],
        }
    )
