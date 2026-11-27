from typing import Annotated, Literal, Self
from uuid import UUID

import httpx2 as httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, JsonValue, SecretStr, model_validator

from senly.metering.budget import Amount
from senly.metering.models import NativeMeasurement


class ProviderEndpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    environment_id: UUID
    organization_id: UUID
    endpoint_ref: UUID
    mode: Literal["SIMULATED", "PRODUCTION"]
    provider: Annotated[str, Field(min_length=1, max_length=100)]
    region: Annotated[str, Field(min_length=1, max_length=100)]
    base_url: HttpUrl
    credential_purpose: Annotated[str, Field(min_length=1, max_length=128)]
    timeout_ms: Annotated[int, Field(gt=0)]
    max_response_bytes: Annotated[int, Field(gt=0)]
    protocol: Literal["senly_native", "openai_chat"] = "senly_native"

    @model_validator(mode="after")
    def validate_endpoint(self) -> Self:
        if any(
            (
                self.base_url.username,
                self.base_url.password,
                self.base_url.query,
                self.base_url.fragment,
            )
        ):
            raise ValueError("模型服务地址不能包含凭据、query或fragment")
        if self.base_url.scheme != "https" and not (
            self.mode == "SIMULATED" and self.base_url.host == "127.0.0.1"
        ):
            raise ValueError("模型服务需要HTTPS，模拟服务允许明确的本机地址")
        return self


class ProviderInvocation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: UUID
    model_version: Annotated[str, Field(min_length=1, max_length=200)]
    capability: Annotated[str, Field(min_length=1, max_length=64)]
    input: JsonValue
    max_output_units: Annotated[int, Field(ge=0)]
    trace_id: Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
    span_id: Annotated[str, Field(pattern="^[a-f0-9]{16}$")]
    initiator_id: UUID
    executor_id: UUID
    run_id: UUID
    step_id: UUID


class ProviderReply(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    call_id: UUID
    model_version: Annotated[str, Field(min_length=1, max_length=200)]
    provider_request_id: Annotated[str, Field(min_length=1, max_length=256)] | None
    status: Literal["Completed", "Cancelled", "Unknown", "NotSent"]
    output: JsonValue
    native_usage: tuple[NativeMeasurement, ...]
    input_units: Amount | None
    output_units: Amount | None
    usage_state: Literal["Known", "Unknown"]
    raw_usage: dict[str, JsonValue]
    source_key: Annotated[str, Field(min_length=1, max_length=256)]
    evidence_ref: UUID

    @model_validator(mode="after")
    def validate_reply(self) -> Self:
        if self.status in {"Completed", "Cancelled"} and self.provider_request_id is None:
            raise ValueError("模型回执缺少原请求编号")
        if self.status != "Completed" and self.output is not None:
            raise ValueError("非完成模型回执不能声明完成输出")
        if self.usage_state == "Known" and not self.native_usage:
            raise ValueError("已取得用量需要实际原生字段")
        return self


class ProviderTransport:
    def __init__(self, endpoint: ProviderEndpoint) -> None:
        self.endpoint = endpoint

    def _request(
        self,
        method: str,
        path: str,
        credential: SecretStr,
        call_id: UUID,
        model_version: str,
        *,
        invocation: ProviderInvocation | None = None,
    ) -> ProviderReply:
        endpoint = self.endpoint
        headers = {
            "Authorization": "Bearer " + credential.get_secret_value(),
            "Accept": "application/json",
            "Idempotency-Key": str(call_id),
        }
        with httpx.Client(
            base_url=str(endpoint.base_url).rstrip("/") + "/",
            transport=httpx.HTTPTransport(retries=0, trust_env=False),
            follow_redirects=False,
            trust_env=False,
            timeout=endpoint.timeout_ms / 1000,
        ) as client:
            with client.stream(
                method,
                path,
                headers=headers,
                json=invocation.model_dump(mode="json") if invocation is not None else None,
            ) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(data) + len(chunk) > endpoint.max_response_bytes:
                        raise ValueError("模型回执超过登记的响应容量")
                    data.extend(chunk)
                reply = ProviderReply.model_validate_json(data)
        if (reply.call_id, reply.model_version) != (call_id, model_version):
            raise ValueError("模型回执与原调用及固定版本不一致")
        return reply

    def invoke(self, invocation: ProviderInvocation, credential: SecretStr) -> ProviderReply:
        return self._request(
            "POST", "invoke", credential, invocation.call_id, invocation.model_version,
            invocation=invocation,
        )

    def read_original_receipt(
        self, call_id: UUID, model_version: str, credential: SecretStr,
    ) -> ProviderReply:
        return self._request("GET", f"calls/{call_id}", credential, call_id, model_version)

    def query_original(
        self, invocation: ProviderInvocation, credential: SecretStr
    ) -> ProviderReply:
        return self.read_original_receipt(invocation.call_id, invocation.model_version, credential)

    def cancel_original(
        self, invocation: ProviderInvocation, credential: SecretStr
    ) -> ProviderReply:
        return self._request(
            "POST", f"calls/{invocation.call_id}/cancel", credential, invocation.call_id,
            invocation.model_version,
        )
