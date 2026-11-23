import hmac
import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from threading import Thread
from uuid import UUID, uuid4

import httpx2 as httpx
import pytest
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from pydantic import HttpUrl, SecretStr
from senly.contracts.metering_models import (
    MeteringUsageCategory,
    MeteringUsageRole,
    MeteringUsageState,
)
from senly.metering.models import NativeMeasurement
from senly.model_gateway.provider import (
    ProviderEndpoint,
    ProviderInvocation,
    ProviderReply,
    ProviderTransport,
)


@dataclass
class SimulatedProvider:
    credential: SecretStr = field(repr=False)
    requests: list[ProviderInvocation] = field(default_factory=list[ProviderInvocation])
    replies: dict[UUID, ProviderReply] = field(default_factory=dict[UUID, ProviderReply])
    query_count: int = 0
    cancel_count: int = 0
    fail_status: int | None = None
    fail_after_accept: bool = False
    mismatch_call: bool = False
    output_length: int = 0


@pytest.fixture
def provider_server() -> Iterator[tuple[ProviderTransport, SimulatedProvider]]:
    state = SimulatedProvider(credential=SecretStr("SIMULATED-model-service-credential"))
    app = FastAPI()

    def authorize(authorization: str) -> None:
        expected = "Bearer " + state.credential.get_secret_value()
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(403, "当前模拟调用身份无效")

    @app.post("/invoke")
    async def invoke(request: ProviderInvocation, authorization: str = Header()) -> ProviderReply:
        authorize(authorization)
        state.requests.append(request)
        if state.fail_status is not None:
            raise HTTPException(state.fail_status, "SIMULATED模型接口返回明确失败")
        reply = ProviderReply(
            call_id=uuid4() if state.mismatch_call else request.call_id,
            model_version=request.model_version,
            provider_request_id=f"SIMULATED-provider-{request.call_id}",
            status="Completed",
            output={
                "mode": "SIMULATED",
                "capability": request.capability,
                "received": request.input,
                "content": "测" * state.output_length,
            },
            native_usage=(
                NativeMeasurement(
                    source_field="request_count",
                    native_unit="request",
                    quantity="1",
                    state=MeteringUsageState.Known,
                    category=MeteringUsageCategory.REQUEST,
                    accounting_role=MeteringUsageRole.INDEPENDENT,
                    included_in=[],
                    reason=None,
                    evidence_ref=f"SIMULATED-usage-{request.call_id}",
                ),
            ),
            input_units=None,
            output_units=None,
            usage_state="Known",
            raw_usage={"request_count": "1", "mode": "SIMULATED"},
            source_key=f"SIMULATED-usage-{request.call_id}",
            evidence_ref=uuid4(),
        )
        state.replies[request.call_id] = reply
        if state.fail_after_accept:
            raise HTTPException(503, "SIMULATED原请求已接收，响应暂时不可用")
        return reply

    @app.get("/calls/{call_id}")
    async def query(call_id: UUID, authorization: str = Header()) -> ProviderReply:
        authorize(authorization)
        state.query_count += 1
        return state.replies[call_id]

    @app.post("/calls/{call_id}/cancel")
    async def cancel(call_id: UUID, authorization: str = Header()) -> ProviderReply:
        authorize(authorization)
        state.cancel_count += 1
        original = state.replies[call_id]
        cancelled = original.model_copy(
            update={
                "status": "Cancelled",
                "output": None,
                "source_key": f"SIMULATED-cancel-{call_id}",
            }
        )
        state.replies[call_id] = cancelled
        return cancelled

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    thread = Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        endpoint = ProviderEndpoint(
            environment_id=uuid4(),
            organization_id=uuid4(),
            endpoint_ref=uuid4(),
            mode="SIMULATED",
            provider="SIMULATED-native-model-service",
            region="SIMULATED-local",
            base_url=HttpUrl(f"http://127.0.0.1:{listener.getsockname()[1]}/"),
            credential_purpose="cp01.model_call",
            timeout_ms=5000,
            max_response_bytes=8192,
        )
        yield ProviderTransport(endpoint), state
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        assert not thread.is_alive()


def invocation(capability: str = "LLM") -> ProviderInvocation:
    return ProviderInvocation(
        call_id=uuid4(),
        model_version="SIMULATED-model-v1",
        capability=capability,
        input={"text": "SIMULATED实际HTTP输入"},
        max_output_units=100,
        trace_id=uuid4().hex,
        span_id=uuid4().hex[:16],
        initiator_id=uuid4(),
        executor_id=uuid4(),
        run_id=uuid4(),
        step_id=uuid4(),
    )


@pytest.mark.parametrize("capability", ["LLM", "Embedding", "Rerank", "ASR", "Vision"])
def test_native_http_transport_preserves_each_model_category_and_original_queries(
    provider_server: tuple[ProviderTransport, SimulatedProvider], capability: str
) -> None:
    transport, source = provider_server
    request = invocation(capability)
    reply = transport.invoke(request, source.credential)
    assert reply.call_id == request.call_id and reply.usage_state == "Known"
    assert isinstance(reply.output, dict) and reply.output["capability"] == capability
    assert reply.native_usage[0].native_unit == "request"
    queried = transport.query_original(request, source.credential)
    assert queried == reply
    cancelled = transport.cancel_original(request, source.credential)
    assert cancelled.status == "Cancelled" and cancelled.native_usage == reply.native_usage
    assert source.requests == [request]
    assert source.query_count == 1 and source.cancel_count == 1


def test_native_http_failure_does_not_retry_the_provider_request(
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    transport, source = provider_server
    source.fail_status = 503
    with pytest.raises(httpx.HTTPStatusError):
        transport.invoke(invocation(), source.credential)
    assert len(source.requests) == 1


def test_native_http_reply_must_match_original_call_and_response_capacity(
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    transport, source = provider_server
    source.mismatch_call = True
    with pytest.raises(ValueError, match="原调用"):
        transport.invoke(invocation(), source.credential)
    source.mismatch_call = False
    source.output_length = 10000
    with pytest.raises(ValueError, match="响应容量"):
        transport.invoke(invocation(), source.credential)
    assert len(source.requests) == 2


def test_application_identity_cannot_call_the_provider_without_cp01_credential(
    provider_server: tuple[ProviderTransport, SimulatedProvider],
) -> None:
    transport, source = provider_server
    with pytest.raises(httpx.HTTPStatusError) as rejected:
        transport.invoke(invocation(), SecretStr("SIMULATED-application-identity"))
    assert rejected.value.response.status_code == 403
    assert source.requests == []
