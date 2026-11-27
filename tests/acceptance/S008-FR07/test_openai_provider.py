import json
import threading
from collections.abc import Generator
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from uuid import uuid4

import httpx2 as httpx
import pytest
from pydantic import HttpUrl, SecretStr
from senly.contracts.metering_models import (
    MeteringUsageCategory,
    MeteringUsageRole,
    MeteringUsageState,
)
from senly.model_gateway.openai_provider import (
    OpenAIProviderTransport,
    create_provider_transport,
)
from senly.model_gateway.provider import (
    ProviderEndpoint,
    ProviderInvocation,
    ProviderTransport,
)


class _StubOpenAIState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail_status: int | None = None
        self.content = "根据《测试药品手册》，阿莫西林胶囊需在20℃以下密封保存。"
        self.prompt_tokens = 128
        self.completion_tokens = 36
        self.cache_hit_tokens: int | None = 32
        self.request_id = "chatcmpl-test-001"


@pytest.fixture
def openai_server() -> Generator[tuple[OpenAIProviderTransport, _StubOpenAIState]]:
    state = _StubOpenAIState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            body = json.loads(raw.decode("utf-8"))
            state.requests.append(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "body": body,
                }
            )
            if state.fail_status is not None:
                self.send_response(state.fail_status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"upstream failure"}}')
                return
            usage: dict[str, Any] = {
                "prompt_tokens": state.prompt_tokens,
                "completion_tokens": state.completion_tokens,
                "total_tokens": state.prompt_tokens + state.completion_tokens,
            }
            if state.cache_hit_tokens is not None:
                usage["prompt_cache_hit_tokens"] = state.cache_hit_tokens
            payload = {
                "id": state.request_id,
                "object": "chat.completion",
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": state.content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": usage,
            }
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    endpoint = ProviderEndpoint(
        environment_id=uuid4(),
        organization_id=uuid4(),
        endpoint_ref=uuid4(),
        mode="SIMULATED",
        provider="deepseek",
        region="cn-east",
        base_url=HttpUrl(f"http://127.0.0.1:{port}/v1"),
        credential_purpose="cp01.chat",
        timeout_ms=5000,
        max_response_bytes=65536,
        protocol="openai_chat",
    )
    transport = create_provider_transport(endpoint)
    assert isinstance(transport, OpenAIProviderTransport)
    try:
        yield transport, state
    finally:
        server.shutdown()
        server.server_close()


def _invocation(input_value: Any) -> ProviderInvocation:
    return ProviderInvocation(
        call_id=uuid4(),
        model_version="deepseek-chat",
        capability="LLM",
        input=input_value,
        max_output_units=512,
        trace_id="a" * 32,
        span_id="b" * 16,
        initiator_id=uuid4(),
        executor_id=uuid4(),
        run_id=uuid4(),
        step_id=uuid4(),
    )


def test_openai_transport_maps_chat_completions_and_native_usage(
    openai_server: tuple[OpenAIProviderTransport, _StubOpenAIState],
) -> None:
    transport, state = openai_server
    inv = _invocation(
        {
            "system": "你是一位严谨的企业知识助手。",
            "text": "阿莫西林胶囊如何保存？",
            "temperature": 0.1,
        }
    )
    reply = transport.invoke(inv, SecretStr("sk-test-secret-value"))
    assert len(state.requests) == 1
    assert state.requests[0]["path"] == "/v1/chat/completions"
    assert state.requests[0]["auth"] == "Bearer sk-test-secret-value"
    assert state.requests[0]["body"]["model"] == "deepseek-chat"
    assert state.requests[0]["body"]["max_tokens"] == 512
    assert state.requests[0]["body"]["temperature"] == 0.1
    assert len(state.requests[0]["body"]["messages"]) == 2

    assert reply.call_id == inv.call_id
    assert reply.model_version == "deepseek-chat"
    assert reply.provider_request_id == "chatcmpl-test-001"
    assert reply.status == "Completed"
    assert reply.usage_state == "Known"
    assert reply.input_units == Decimal(128)
    assert reply.output_units == Decimal(36)
    assert isinstance(reply.output, dict)
    assert reply.output["text"] == state.content

    by_field = {item.source_field: item for item in reply.native_usage}
    assert by_field["prompt_tokens"].quantity == "128"
    assert by_field["prompt_tokens"].category == MeteringUsageCategory.INPUT
    assert by_field["prompt_tokens"].accounting_role == MeteringUsageRole.INDEPENDENT
    assert by_field["prompt_tokens"].state == MeteringUsageState.Known
    assert by_field["completion_tokens"].quantity == "36"
    assert by_field["completion_tokens"].category == MeteringUsageCategory.OUTPUT
    assert by_field["prompt_cache_hit_tokens"].quantity == "32"
    assert by_field["prompt_cache_hit_tokens"].category == MeteringUsageCategory.CACHE_READ
    assert by_field["prompt_cache_hit_tokens"].accounting_role == MeteringUsageRole.SUBSET


def test_openai_transport_does_not_retry_on_upstream_error(
    openai_server: tuple[OpenAIProviderTransport, _StubOpenAIState],
) -> None:
    transport, state = openai_server
    state.fail_status = 502
    with pytest.raises(httpx.HTTPStatusError):
        transport.invoke(_invocation("hello"), SecretStr("sk-test"))
    assert len(state.requests) == 1


def test_factory_preserves_senly_native_transport() -> None:
    endpoint = ProviderEndpoint(
        environment_id=uuid4(),
        organization_id=uuid4(),
        endpoint_ref=uuid4(),
        mode="SIMULATED",
        provider="SIMULATED-model-directory",
        region="SIMULATED-local",
        base_url=HttpUrl("http://127.0.0.1:18080/__simulation/provider/"),
        credential_purpose="cp01.model_verify",
        timeout_ms=5000,
        max_response_bytes=65536,
    )
    transport = create_provider_transport(endpoint)
    assert type(transport) is ProviderTransport
