from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from senly.contracts.identity_models import AuthorizationResourceKind, PermissionSetDefinition

from tests.engineering.test_model_verification_assets import capability_registry


@pytest.mark.parametrize("kind", ["ASSET_REVISION", "SERVICE_IDENTITY"])
def test_permission_set_names_actual_asset_and_service_resource_kinds(kind: str) -> None:
    now = datetime.now(UTC)
    scope_id = str(uuid4())
    content: dict[str, Any] = {
        "kind": "PERMISSION_SET",
        "name": "SIMULATED已批准资源权限",
        "role_id": str(uuid4()),
        "owner_id": str(uuid4()),
        "grantable_scope_ref": scope_id,
        "source_policy_ref": str(uuid4()),
        "entries": [
            {
                "resource_kind": kind,
                "resource_id": str(uuid4()),
                "resource_revision": "1",
                "actions": [
                    "asset_revision.read"
                    if kind == "ASSET_REVISION"
                    else "service_identity.delegate"
                ],
                "scope_ref": scope_id,
                "purpose": "SIMULATED-M03",
                "valid_from": (now - timedelta(minutes=1)).isoformat(),
                "expires_at": (now + timedelta(hours=1)).isoformat(),
                "source_permission_ref": None,
            }
        ],
    }
    capability_registry().validate_reference(
        "urn:senly:lld:identity:1.0.0#/$defs/PermissionSetDefinition", content
    )
    definition = PermissionSetDefinition.model_validate(content)
    assert definition.entries[0].resource_kind == AuthorizationResourceKind(kind)
