import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from pydantic import ValidationError
from senly.context.models import (
    ContextCaptureInput,
    ContextGuidanceInput,
    ContextGuidanceView,
    GuidanceStepView,
)
from senly.context.service import Context, ContextFailure
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.model_gateway.openai_provider import _build_messages
from senly_device.application import create_application
from senly_device.protocol import NativeProtocol
from senly_device.server import create_listener
from senly_device.simulation import (
    LocalCaptureAdapter,
    LocalDictationAdapter,
    SimulatedInputAdapter,
)
from test_coordinator import scenario


def _protocol_with_adapters(tmp_path: Path):
    coordinator, session, lease, command = scenario(tmp_path)
    root = Path(__file__).parents[2]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in (
            "native.schema.json",
            "shared.schema.json",
            "core.schema.json",
            "metering.schema.json",
        )
    ]
    registry = SchemaRegistry(documents[0], documents[1:])
    key = Ed25519PrivateKey.generate()
    protocol = NativeProtocol(
        registry, coordinator, frozenset({"senly://desktop"}), key.public_key()
    )
    adapter = SimulatedInputAdapter()
    capture_adapter = LocalCaptureAdapter()
    dictation_adapter = LocalDictationAdapter()
    return protocol, adapter, capture_adapter, dictation_adapter, command, session


def test_device_executor_capture_dictation_and_independent_stop(tmp_path: Path) -> None:
    protocol, adapter, capture_adapter, dictation_adapter, command, session = _protocol_with_adapters(
        tmp_path
    )
    app = create_application(
        protocol,
        adapter.execute,
        capture_adapter=capture_adapter,
        dictation_adapter=dictation_adapter,
    )
    target_ref = str(session.target_ref)
    grant_id = str(uuid4())
    base = {
        "protocol_version": command.protocol_version,
        "message_id": str(uuid4()),
        "device_session_id": str(session.device_session_id),
        "action_id": str(uuid4()),
        "deadline": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    }
    with TestClient(app) as client:
        sub = client.post(
            "/native",
            json={**base, "method": "subscribeDeviceEvents", "parameters": {"cursor": None}},
            headers={"X-Native-Origin": "senly://desktop"},
        ).json()
        sub_result = client.get(
            "/results/" + sub["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()

        cap = client.post(
            "/native",
            json={
                **base,
                "message_id": str(uuid4()),
                "action_id": str(uuid4()),
                "method": "requestCapture",
                "parameters": {"context_grant_id": grant_id, "target_ref": target_ref},
            },
            headers={"X-Native-Origin": "senly://desktop"},
        )
        assert cap.status_code == 200
        cap_json = cap.json()
        assert cap_json["status"] == "Succeeded"
        cap_result = client.get(
            "/results/" + cap_json["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert cap_result["context_grant_id"] == grant_id
        assert cap_result["resource_versions"][0]["version"] == "1"

        dict_resp = client.post(
            "/native",
            json={
                **base,
                "message_id": str(uuid4()),
                "action_id": str(uuid4()),
                "method": "requestDictation",
                "parameters": {"context_grant_id": grant_id, "target_ref": target_ref},
            },
            headers={"X-Native-Origin": "senly://desktop"},
        )
        assert dict_resp.status_code == 200
        dict_result = client.get(
            "/results/" + dict_resp.json()["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert dict_result["confirmed"] is False

        events = client.get("/events/" + sub_result["subscription_id"]).json()
        assert [ev["event_type"] for ev in events] == ["capture.updated", "speech.updated"]

        stop_cap = client.post(
            "/native",
            json={
                **base,
                "message_id": str(uuid4()),
                "action_id": str(uuid4()),
                "method": "stopCapture",
                "parameters": {"reason": "user stopped capture"},
            },
            headers={"X-Native-Origin": "senly://desktop"},
        )
        assert stop_cap.status_code == 200
        stop_cap_result = client.get(
            "/results/" + stop_cap.json()["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert stop_cap_result["stopped_capabilities"] == ["capture"]

        stop_speech = client.post(
            "/native",
            json={
                **base,
                "message_id": str(uuid4()),
                "action_id": str(uuid4()),
                "method": "stopSpeech",
                "parameters": {"reason": "user stopped speech"},
            },
            headers={"X-Native-Origin": "senly://desktop"},
        )
        assert stop_speech.status_code == 200
        stop_speech_result = client.get(
            "/results/" + stop_speech.json()["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert stop_speech_result["stopped_capabilities"] == ["speech"]


def test_openai_provider_multimodal_message_validation() -> None:
    payload = {
        "messages": [
            {"role": "system", "content": "指导助手"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "分析截图"},
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64,/9j/4AAQSkZJRg=="},
                    },
                ],
            },
        ]
    }
    parsed = _build_messages(payload)
    assert len(parsed) == 2
    assert parsed[1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")

    with pytest.raises(ValueError):
        _build_messages(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": "javascript:alert(1)"}},
                        ],
                    }
                ]
            }
        )


def test_context_capture_validation_and_guidance_revoke_purge() -> None:
    with pytest.raises(ValidationError):
        ContextCaptureInput(
            capture_ref=uuid4(),
            context_grant_id=uuid4(),
            target_ref=uuid4(),
            window_title="ERP",
            image_data_url="https://untrusted.example/img.png",
        )

    env_id, org_id, principal_id, grant_id, target_id, capture_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    grant_row = {
        "environment_id": str(env_id),
        "organization_id": str(org_id),
        "context_grant_id": str(grant_id),
        "version": 1,
        "created_at": now,
        "created_by": str(principal_id),
        "updated_at": now,
        "device_session_id": str(uuid4()),
        "principal_id": str(principal_id),
        "types": ["window"],
        "targets": [str(target_id)],
        "purpose": "窗口多模态指导",
        "expires_at": now + timedelta(hours=1),
        "scope_ref": str(org_id),
        "processing_region": "华南一区",
        "retention_policy_id": str(uuid4()),
        "state": "Active",
        "revocation_ref": None,
        "capture_stopped_receipt_ref": None,
        "revoke_reason": None,
    }
    fake_conn = MagicMock()
    policy = RetentionPolicy(
        environment_id=env_id,
        organization_id=org_id,
        retention_policy_id=UUID(grant_row["retention_policy_id"]),
        source_ref="SIMULATED-FR35",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(days=1),
    )
    policy_source = SimulatedRetentionPolicySource((policy,))
    seen_images: list[str | None] = []

    def fake_guidance(
        *,
        context: TrustedExecutionContext,
        grant_id: object,
        target_ref: object,
        question: str,
        window_title: str,
        image_data_url: str | None = None,
        text_excerpt: str | None = None,
    ) -> ContextGuidanceView:
        del context, question, window_title, text_excerpt
        seen_images.append(image_data_url)
        return ContextGuidanceView(
            guidance_id=uuid4(),
            context_grant_id=grant_id,  # type: ignore[arg-type]
            target_ref=target_ref,  # type: ignore[arg-type]
            summary="识别为 ERP 补货单界面，下一步核对门店安全库存。",
            steps=[
                GuidanceStepView(
                    step_index=1,
                    title="核对缺口数量",
                    instruction="点击补货数量栏，确认不低于建议值。",
                    highlight_region="中间表单第 3 行",
                    caution="提交前仍需人工审核。",
                )
            ],
            model_run_id=uuid4(),
            model_call_id=uuid4(),
            model_version="vision-test-v1",
            provider_request_id="req-vision-001",
            created_at=datetime.now(UTC),
        )

    fake_engine = MagicMock()
    fake_engine.begin.return_value.__enter__.return_value = fake_conn
    audit = MagicMock(spec=AuditStore)
    service = Context(fake_engine, audit, policy_source, guidance_generator=fake_guidance)
    service._replay = MagicMock(return_value=None)  # type: ignore[method-assign]
    service._remember = MagicMock()  # type: ignore[method-assign]
    service._grant_row = MagicMock(return_value=grant_row)  # type: ignore[method-assign]
    service._target_name = MagicMock(return_value="ERP 门店补货")  # type: ignore[method-assign]

    write_ctx = TrustedExecutionContext(
        environment_id=env_id,
        organization_id=org_id,
        resource_id=UUID(int=0),
        action="context_grant.write",
        purpose="窗口多模态指导",
        initiator_id=principal_id,
        executor_id=principal_id,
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
    read_ctx = write_ctx.model_copy(update={"action": "context_grant.read"})

    sample_img = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD="
    capture = service.register_capture(
        write_ctx,
        ContextCaptureInput(
            capture_ref=capture_id,
            context_grant_id=grant_id,
            target_ref=target_id,
            window_title="ERP · 门店补货单",
            image_data_url=sample_img,
            width=960,
            height=600,
        ),
        "cap-key-1",
    )
    assert capture.window_title == "ERP · 门店补货单"
    assert service.get_capture(read_ctx, capture_id).image_data_url == sample_img

    guidance = service.generate_guidance(
        read_ctx,
        ContextGuidanceInput(
            context_grant_id=grant_id,
            target_ref=target_id,
            capture_ref=capture_id,
            question="如何填写当前窗口？",
        ),
        "guidance-key-1",
    )
    assert seen_images == [sample_img]
    assert guidance.steps[0].highlight_region == "中间表单第 3 行"

    # Simulate revocation: next access must block and purge transient capture
    revoked_row = dict(grant_row, state="Revoked")
    service._grant_row = MagicMock(return_value=revoked_row)  # type: ignore[method-assign]
    with pytest.raises(ContextFailure) as exc:
        service.get_capture(read_ctx, capture_id)
    assert exc.value.status_code == 403
    assert service._captures == {}


def test_browser_extension_bridge_and_electron_heysenly_runtime(tmp_path: Path) -> None:
    protocol, adapter, capture_adapter, dictation_adapter, command, session = _protocol_with_adapters(
        tmp_path
    )
    socket_directory = Path(".s")
    socket_directory.mkdir(mode=0o700, exist_ok=True)
    socket_path = socket_directory / ("hs-" + uuid4().hex[:10] + ".sock")
    listener = create_listener(socket_path)
    app = create_application(
        protocol,
        adapter.execute,
        capture_adapter=capture_adapter,
        dictation_adapter=dictation_adapter,
    )
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    thread = Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started

        status_payload = {
            "protocol_version": command.protocol_version,
            "message_id": str(uuid4()),
            "device_session_id": str(session.device_session_id),
            "action_id": str(uuid4()),
            "deadline": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            "method": "getSessionStatus",
            "parameters": {},
        }
        stop_payload = {
            **status_payload,
            "message_id": str(uuid4()),
            "action_id": str(uuid4()),
            "method": "stopInput",
            "parameters": {"reason": "electron integration stop"},
        }
        payload_file = tmp_path / "heysenly-electron-payload.json"
        payload_file.write_text(
            json.dumps(
                {
                    "device_session_id": str(session.device_session_id),
                    "statusPayload": status_payload,
                    "stopPayload": stop_payload,
                }
            ),
            encoding="utf-8",
        )

        # Verify built browser extension bridge enforces allowlist + calls native_host over UDS
        ext_script = """
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createNativeBridge } from './apps/browser-extension/dist/index.js';
const socketPath = process.env.EXT_SOCKET_PATH;
const msg = JSON.parse(process.env.EXT_REQ_JSON);
assert.throws(() => createNativeBridge({ id: 'bad-ext', async sendNativeMessage() {} }, 'senly-ext-v1'));
const bridge = createNativeBridge({
  id: 'senly-ext-v1',
  async sendNativeMessage(_host, payload) {
    const body = JSON.stringify(payload);
    const frame = Buffer.alloc(4 + Buffer.byteLength(body));
    frame.writeUInt32LE(Buffer.byteLength(body), 0);
    frame.write(body, 4, 'utf8');
    const out = execFileSync(process.env.PY_BIN, ['-m', 'senly_device.native_host', 'senly://desktop'], {
      input: frame,
      env: { ...process.env, SENLY_NATIVE_SOCKET: socketPath },
    });
    const len = out.readUInt32LE(0);
    return JSON.parse(out.subarray(4, 4 + len).toString('utf8'));
  }
}, 'senly-ext-v1');
const res = await bridge.request(msg);
assert.equal(res.status, 'Succeeded');
console.log(JSON.stringify({ extension_bridge_ok: true, result_ref: res.result_ref }));
"""
        py_env = dict(os.environ)
        py_env["PY_BIN"] = sys.executable
        py_env["SENLY_NATIVE_ORIGINS"] = json.dumps(["senly://desktop"])
        py_env["EXT_SOCKET_PATH"] = str(socket_path)
        py_env["EXT_REQ_JSON"] = json.dumps(status_payload)
        py_env["PYTHONPATH"] = os.pathsep.join(
            [
                str(Path("services/device-executor").resolve()),
                str(Path("services/platform/src").resolve()),
            ]
        )
        ext_run = subprocess.run(
            ["node", "--input-type=module", "-e", ext_script],
            env=py_env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert ext_run.returncode == 0, ext_run.stdout + ext_run.stderr
        assert json.loads(ext_run.stdout)["extension_bridge_ok"] is True

        # Verify Electron startHeySenlyDesktop headless runtime
        electron_env = dict(os.environ)
        electron_env.pop("ELECTRON_RUN_AS_NODE", None)
        electron = subprocess.run(
            [
                "node_modules/.bin/electron",
                "tests/device/electron-heysenly-runtime.mjs",
                str(socket_path),
                str(payload_file),
            ],
            env=electron_env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert electron.returncode == 0, electron.stdout + electron.stderr
        result = json.loads(electron.stdout)
        assert result["electron_version"] == "45.2.3"
        assert result["security_isolated"] is True
        assert result["status_succeeded"] is True
        assert result["stop_succeeded"] is True
        assert result["same_origin_nav_ok"] is True
        assert result["external_nav_blocked"] is True
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        if socket_path.exists():
            socket_path.unlink()
