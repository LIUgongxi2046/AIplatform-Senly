import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import rfc8785
from senly.assets import revisions as asset_revisions
from senly.assets.errors import AssetFailure
from senly.assets.revisions import KIND_SCHEMAS
from senly.contracts.capability_models import CapabilityVerificationResult
from senly.contracts.catalog_models import AssetContentView
from senly.contracts.registry import SchemaRegistry


def verification_contents(
    environment_id: UUID, organization_id: UUID, owner_id: UUID, purpose: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    current = datetime.now(UTC)
    environment, organization, owner = str(environment_id), str(organization_id), str(owner_id)
    input_ref = str(uuid4())
    price, mapping, source = (str(uuid4()) for _ in range(3))
    configuration: dict[str, Any] = {
        "provider": "SIMULATED",
        "model_version": "SIMULATED-verification-1",
        "endpoint_ref": str(uuid4()),
        "region": "SIMULATED-local",
        "credential_ref": str(uuid4()),
        "auth_policy_ref": str(uuid4()),
        "capabilities": [
            {
                "name": "text",
                "input_schema_ref": str(uuid4()),
                "output_schema_ref": str(uuid4()),
                "limits_ref": str(uuid4()),
            }
        ],
        "input_limits_ref": str(uuid4()),
        "output_limits_ref": str(uuid4()),
        "usage_schema_ref": str(uuid4()),
        "usage_mapping_ref": mapping,
        "pricing_version": price,
        "native_unit": "token",
        "data_policy_ref": str(uuid4()),
        "retention_policy_id": str(uuid4()),
        "service_objective_ref": str(uuid4()),
        "timeout_ms": 1000,
    }
    profile: dict[str, Any] = {
        "kind": "MODEL_VERIFICATION_PROFILE",
        "name": "SIMULATED模型验证配置",
        "owner_id": owner,
        "model_id": str(uuid4()),
        "model_revision": "1",
        "configuration": configuration,
        "capability": "text",
        "input_ref": input_ref,
        "input_checksum": "a" * 64,
        "purpose": purpose,
        "scope_ref": str(uuid4()),
        "budget_scope_id": str(uuid4()),
        "endpoint": {
            "environment_id": environment,
            "organization_id": organization,
            "endpoint_ref": configuration["endpoint_ref"],
            "mode": "SIMULATED",
            "provider": "SIMULATED",
            "region": "SIMULATED-local",
            "base_url": "http://127.0.0.1:8080/",
            "credential_purpose": "model.invoke",
            "timeout_ms": 1000,
            "max_response_bytes": 100000,
        },
        "tokenizer": {
            "tokenizer_ref": str(uuid4()),
            "encoding_name": "cl100k_base",
            "library_version": "0.14.0",
            "source_ref": source,
            "source_version": "1",
        },
        "capacity": {"input_tokens": 512, "output_tokens": 32, "context_tokens": 1024},
        "pricing": {
            "pricing_version": price,
            "currency": "CNY",
            "source_ref": source,
            "source_version": "1",
            "usage_mapping_ref": mapping,
            "rates": [
                {
                    "source_field": "input_tokens",
                    "native_unit": "token",
                    "unit_amount": "0.01",
                    "unit_quantity": "1000",
                }
            ],
            "rounding": "ROUND_HALF_EVEN",
        },
        "max_output_tokens": 32,
        "reservation_amount": "0.01",
        "required_checks": [{"check_id": "endpoint", "required": True}],
        "valid_from": current.isoformat(),
        "expires_at": (current + timedelta(hours=1)).isoformat(),
        "evidence_refs": ["SIMULATED-verification-policy:1"],
    }
    input_content: dict[str, Any] = {
        "kind": "MODEL_VERIFICATION_INPUT",
        "name": "SIMULATED模型验证输入",
        "owner_id": owner,
        "purpose": profile["purpose"],
        "input": {"text": "验证当前模型接入"},
        "input_schema": {
            "type": "object",
            "required": ["text"],
            "properties": {"text": {"type": "string"}},
            "additionalProperties": False,
        },
        "source_refs": [source],
        "source_bindings": [
            {
                "source_policy_ref": str(uuid4()),
                "source_policy_version": "1",
                "source_id": source,
                "source_version": "1",
                "acl_version": "1",
                "license_ref": str(uuid4()),
                "retention_policy_id": configuration["retention_policy_id"],
            }
        ],
        "data_policy_ref": configuration["data_policy_ref"],
        "retention_policy_id": configuration["retention_policy_id"],
    }
    return profile, input_content


def capability_registry() -> SchemaRegistry:
    root = Path(__file__).resolve().parents[2]
    documents = [
        json.loads(path.read_text())
        for path in (root / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    schema = next(item for item in documents if item["$id"] == "urn:senly:lld:capabilities:1.0.0")
    return SchemaRegistry(schema, [item for item in documents if item is not schema])


def test_model_verification_profile_and_input_have_published_content_schemas() -> None:
    registry = capability_registry()
    current = datetime.now(UTC)
    environment, organization, owner = (uuid4() for _ in range(3))
    profile, input_content = verification_contents(
        environment, organization, owner, "SIMULATED模型接入验证"
    )
    registry.validate("ModelVerificationProfileDefinition", profile)
    registry.validate("ModelVerificationInputDefinition", input_content)
    assert KIND_SCHEMAS[profile["kind"]].endswith("/$defs/ModelVerificationProfileDefinition")
    assert KIND_SCHEMAS[input_content["kind"]].endswith("/$defs/ModelVerificationInputDefinition")
    changes: tuple[dict[str, Any], ...] = (
        {"required_checks": []},
        {"input_checksum": "invalid"},
        {"max_output_tokens": -1},
    )
    for changed in changes:
        with pytest.raises(ValueError):
            registry.validate("ModelVerificationProfileDefinition", {**profile, **changed})

    def content(payload: dict[str, Any]) -> AssetContentView:
        return AssetContentView(
            environment_id=environment,
            organization_id=organization,
            content_id=uuid4(),
            kind=payload["kind"],
            schema_version="1.0.0",
            schema_ref=KIND_SCHEMAS[payload["kind"]],
            content=payload,
            checksum=hashlib.sha256(rfc8785.dumps(payload)).hexdigest(),
            created_at=current,
            created_by=owner,
        )

    asset_revisions.validate_model_verification_content(content(profile))
    asset_revisions.validate_model_verification_content(content(input_content))
    invalid_profile = deepcopy(profile)
    invalid_profile["endpoint"]["provider"] = "different-provider"
    with pytest.raises(AssetFailure):
        asset_revisions.validate_model_verification_content(content(invalid_profile))
    invalid_profile = deepcopy(profile)
    invalid_profile["required_checks"] *= 2
    with pytest.raises(AssetFailure):
        asset_revisions.validate_model_verification_content(content(invalid_profile))
    invalid_input = deepcopy(input_content)
    invalid_input["input"] = {"text": 1}
    with pytest.raises(AssetFailure):
        asset_revisions.validate_model_verification_content(content(invalid_input))


def test_pending_verification_preserves_absent_result_and_passed_requires_result() -> None:
    registry = capability_registry()
    pending: dict[str, Any] = {
        "environment_id": str(uuid4()),
        "organization_id": str(uuid4()),
        "verification_id": str(uuid4()),
        "resource_kind": "MODEL",
        "resource_id": str(uuid4()),
        "revision": "1",
        "profile_ref": str(uuid4()),
        "run_id": str(uuid4()),
        "call_ids": [],
        "status": "Pending",
        "checks": [],
        "result_ref": None,
        "error": None,
    }
    registry.validate("CapabilityVerificationResult", pending)
    assert CapabilityVerificationResult.model_validate(pending).result_ref is None
    passed: dict[str, Any] = {
        **pending,
        "status": "Passed",
        "call_ids": [str(uuid4())],
        "checks": [
            {
                "check_id": "endpoint",
                "required": True,
                "status": "Passed",
                "checked_at": datetime.now(UTC).isoformat(),
                "evidence_refs": ["SIMULATED-schema-check"],
                "reason_ref": None,
                "error": None,
            }
        ],
    }
    with pytest.raises(ValueError):
        registry.validate("CapabilityVerificationResult", passed)
    registry.validate("CapabilityVerificationResult", {**passed, "result_ref": str(uuid4())})
