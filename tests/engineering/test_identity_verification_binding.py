import json
from pathlib import Path

from senly.contracts.identity_models import ResourceAuthorizationView

ROOT = Path(__file__).resolve().parents[2]


def test_authorization_verification_run_binding_preserves_legacy_optional_fields() -> None:
    schema = json.loads((ROOT / "design/lld/identity.schema.json").read_text())
    view = schema["$defs"]["ResourceAuthorizationView"]
    for name in ("verification_run_id", "verification_step_id", "verification_job_id"):
        assert view["properties"][name] == {"$ref": "#/$defs/IdentityOptionalId"}
        assert name not in view["required"]
        field = ResourceAuthorizationView.model_fields[name]
        assert not field.is_required()
        assert field.default is None
