import json
from pathlib import Path

from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_native_messages_and_results_resolve_current_shared_types() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    native = json.loads((ROOT / "design/lld/native.schema.json").read_text())
    registry = SchemaRegistry(native, dependencies=[shared, core])
    registry.require_definitions(
        [
            "NativeRequest",
            "NativeResponse",
            "NativeEvent",
            "ExecutionLease",
            "DeviceCommand",
            "SessionStatusResult",
            "CaptureResult",
            "DictationDraftResult",
            "LocalStopResult",
            "SubscriptionResult",
        ]
    )


def test_ac_c02_native_requests_expose_only_documented_preload_methods() -> None:
    native = json.loads((ROOT / "design/lld/native.schema.json").read_text())
    methods = native["$defs"]["NativeRequest"]["properties"]["method"]["enum"]
    assert set(methods) == {
        "getSessionStatus",
        "requestCapture",
        "stopCapture",
        "requestDictation",
        "stopSpeech",
        "stopInput",
        "subscribeDeviceEvents",
    }
    required = native["$defs"]["ExecutionLease"]["required"]
    assert {
        "environment_id",
        "organization_id",
        "principal_id",
        "os_session_id",
        "device_session_id",
        "action_id",
        "target_ref",
        "parameter_hash",
        "fence",
        "expires_at",
        "revoked_at",
    } <= set(required)
