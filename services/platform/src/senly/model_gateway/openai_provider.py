import json
from decimal import Decimal
from typing import Any, cast
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx2 as httpx
from pydantic import JsonValue, SecretStr

from senly.contracts.metering_models import (
    MeteringText,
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


def _validate_message_content(content: Any) -> str | list[dict[str, Any]]:
    if isinstance(content, str):
        return content
    if isinstance(content, list) and content:
        parts: list[dict[str, Any]] = []
        for raw_part in content:
            if not isinstance(raw_part, dict):
                raise ValueError("OpenAI 多模态消息片段必须为对象")
            part_type = raw_part.get("type")
            if part_type == "text":
                text_value = raw_part.get("text")
                if not isinstance(text_value, str) or not text_value.strip():
                    raise ValueError("OpenAI 文本片段必须包含非空字符串 text")
                parts.append({"type": "text", "text": text_value})
            elif part_type == "image_url":
                image_obj = raw_part.get("image_url")
                if not isinstance(image_obj, dict):
                    raise ValueError("OpenAI 图像片段缺少 image_url 对象")
                url_value = image_obj.get("url")
                allowed_prefixes = (
                    "data:image/png;base64,",
                    "data:image/jpeg;base64,",
                    "data:image/webp;base64,",
                    "https://",
                )
                if not isinstance(url_value, str) or not url_value.startswith(allowed_prefixes):
                    raise ValueError("OpenAI 图像 URL 协议或格式不受支持")
                parts.append({"type": "image_url", "image_url": {"url": url_value}})
            else:
                raise ValueError("OpenAI 消息片段类型不支持")
        return parts
    raise ValueError("OpenAI 消息 content 必须为字符串或非空多模态片段列表")


def _build_messages(payload: JsonValue) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        raw_messages = payload.get("messages")
        if isinstance(raw_messages, list) and raw_messages:
            messages: list[dict[str, Any]] = []
            for item in raw_messages:
                if not isinstance(item, dict):
                    raise ValueError("OpenAI 消息列表元素必须为对象")
                role = item.get("role")
                content = item.get("content")
                if not isinstance(role, str) or not role.strip():
                    raise ValueError("OpenAI 消息必须包含字符串 role")
                messages.append({"role": role, "content": _validate_message_content(content)})
            return messages
        messages = []
        system = payload.get("system")
        if isinstance(system, str) and system.strip():
            messages.append({"role": "system", "content": system})
        for key in ("user", "text", "prompt", "question"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                messages.append({"role": "user", "content": value})
                return messages
        messages.append({"role": "user", "content": json.dumps(payload, ensure_ascii=False)})
        return messages
    if isinstance(payload, str):
        return [{"role": "user", "content": payload}]
    return [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def _extract_native_usage(
    raw_usage: dict[str, Any], source_key: str
) -> tuple[tuple[NativeMeasurement, ...], Decimal | None, Decimal | None]:
    measurements: list[NativeMeasurement] = []
    input_units: Decimal | None = None
    output_units: Decimal | None = None

    prompt_tokens = raw_usage.get("prompt_tokens")
    if (
        isinstance(prompt_tokens, int)
        and not isinstance(prompt_tokens, bool)
        and prompt_tokens >= 0
    ):
        input_units = Decimal(prompt_tokens)
        measurements.append(
            NativeMeasurement(
                source_field="prompt_tokens",
                native_unit="token",
                quantity=str(prompt_tokens),
                state=MeteringUsageState.Known,
                category=MeteringUsageCategory.INPUT,
                accounting_role=MeteringUsageRole.INDEPENDENT,
                included_in=[],
                reason=None,
                evidence_ref=source_key,
            )
        )

    completion_tokens = raw_usage.get("completion_tokens")
    if (
        isinstance(completion_tokens, int)
        and not isinstance(completion_tokens, bool)
        and completion_tokens >= 0
    ):
        output_units = Decimal(completion_tokens)
        measurements.append(
            NativeMeasurement(
                source_field="completion_tokens",
                native_unit="token",
                quantity=str(completion_tokens),
                state=MeteringUsageState.Known,
                category=MeteringUsageCategory.OUTPUT,
                accounting_role=MeteringUsageRole.INDEPENDENT,
                included_in=[],
                reason=None,
                evidence_ref=source_key,
            )
        )

    cached_tokens: int | None = None
    cache_field = "prompt_cache_hit_tokens"
    raw_cache = raw_usage.get("prompt_cache_hit_tokens")
    if isinstance(raw_cache, int) and not isinstance(raw_cache, bool) and raw_cache >= 0:
        cached_tokens = raw_cache
    else:
        details_obj = raw_usage.get("prompt_tokens_details")
        if isinstance(details_obj, dict):
            details = cast(dict[str, Any], details_obj)
            detail_cached = details.get("cached_tokens")
            if (
                isinstance(detail_cached, int)
                and not isinstance(detail_cached, bool)
                and detail_cached >= 0
            ):
                cached_tokens = detail_cached
                cache_field = "cached_tokens"

    if cached_tokens is not None and input_units is not None:
        measurements.append(
            NativeMeasurement(
                source_field=cache_field,
                native_unit="token",
                quantity=str(cached_tokens),
                state=MeteringUsageState.Known,
                category=MeteringUsageCategory.CACHE_READ,
                accounting_role=MeteringUsageRole.SUBSET,
                included_in=[MeteringText("prompt_tokens")],
                reason=None,
                evidence_ref=source_key,
            )
        )

    return tuple(measurements), input_units, output_units


def _sanitize_json_dict(value: dict[str, Any]) -> dict[str, JsonValue]:
    serialized = json.dumps(value, ensure_ascii=False)
    parsed: Any = json.loads(serialized)
    if not isinstance(parsed, dict):
        raise ValueError("用量字段必须为 JSON 对象")
    raw_dict = cast(dict[str, JsonValue], parsed)
    return {str(key): item for key, item in raw_dict.items()}


class OpenAIProviderTransport(ProviderTransport):
    def invoke(self, invocation: ProviderInvocation, credential: SecretStr) -> ProviderReply:
        endpoint = self.endpoint
        if endpoint.protocol != "openai_chat":
            raise ValueError("OpenAI 适配层仅适用于 openai_chat 协议端点")
        messages = _build_messages(invocation.input)
        body: dict[str, Any] = {
            "model": invocation.model_version,
            "messages": messages,
            "stream": False,
        }
        if invocation.max_output_units > 0:
            body["max_tokens"] = invocation.max_output_units
        if isinstance(invocation.input, dict):
            temperature = invocation.input.get("temperature")
            if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
                body["temperature"] = temperature

        headers = {
            "Authorization": "Bearer " + credential.get_secret_value(),
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        with httpx.Client(
            base_url=str(endpoint.base_url).rstrip("/") + "/",
            transport=httpx.HTTPTransport(retries=0, trust_env=False),
            follow_redirects=False,
            trust_env=False,
            timeout=endpoint.timeout_ms / 1000,
        ) as client:
            with client.stream(
                "POST",
                "chat/completions",
                headers=headers,
                json=body,
            ) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(data) + len(chunk) > endpoint.max_response_bytes:
                        raise ValueError("模型回执超过登记的响应容量")
                    data.extend(chunk)
                parsed_raw: Any = json.loads(data.decode("utf-8"))

        if not isinstance(parsed_raw, dict):
            raise ValueError("OpenAI 兼容响应格式无效")
        parsed = cast(dict[str, Any], parsed_raw)
        provider_request_id = parsed.get("id")
        if not isinstance(provider_request_id, str) or not provider_request_id.strip():
            raise ValueError("OpenAI 兼容响应缺少请求编号 id")
        choices = parsed.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("OpenAI 兼容响应缺少 choices[0]")
        first_choice = cast(dict[str, Any], choices[0])
        message_obj = first_choice.get("message")
        if not isinstance(message_obj, dict):
            raise ValueError("OpenAI 兼容响应缺少 choices[0].message")
        message = cast(dict[str, Any], message_obj)
        text_output = message.get("content")
        if not isinstance(text_output, str):
            raise ValueError("OpenAI 兼容响应缺少 choices[0].message.content")
        finish_reason = first_choice.get("finish_reason")
        response_model = parsed.get("model")

        source_key = f"openai:{endpoint.provider}:{provider_request_id}"
        evidence_ref = uuid5(
            NAMESPACE_URL, f"senly:openai:{invocation.call_id}:{provider_request_id}"
        )
        raw_usage_obj = parsed.get("usage")
        raw_usage: dict[str, JsonValue] = {}
        native_usage: tuple[NativeMeasurement, ...] = ()
        input_units: Decimal | None = None
        output_units: Decimal | None = None
        if isinstance(raw_usage_obj, dict):
            usage_dict = cast(dict[str, Any], raw_usage_obj)
            raw_usage = _sanitize_json_dict(usage_dict)
            native_usage, input_units, output_units = _extract_native_usage(
                usage_dict, source_key
            )
        usage_state = "Known" if native_usage else "Unknown"
        model_name = (
            response_model if isinstance(response_model, str) else invocation.model_version
        )
        output_payload: dict[str, JsonValue] = {
            "text": text_output,
            "finish_reason": finish_reason if isinstance(finish_reason, str) else None,
            "model": model_name,
        }
        return ProviderReply(
            call_id=invocation.call_id,
            model_version=invocation.model_version,
            provider_request_id=provider_request_id,
            status="Completed",
            output=output_payload,
            native_usage=native_usage,
            input_units=input_units,
            output_units=output_units,
            usage_state=usage_state,
            raw_usage=raw_usage,
            source_key=source_key,
            evidence_ref=evidence_ref,
        )

    def read_original_receipt(
        self, call_id: UUID, model_version: str, credential: SecretStr
    ) -> ProviderReply:
        raise NotImplementedError("OpenAI 兼容接口不支持原调用回执查询")

    def query_original(
        self, invocation: ProviderInvocation, credential: SecretStr
    ) -> ProviderReply:
        raise NotImplementedError("OpenAI 兼容接口不支持原调用回执查询")

    def cancel_original(
        self, invocation: ProviderInvocation, credential: SecretStr
    ) -> ProviderReply:
        raise NotImplementedError("OpenAI 兼容接口不支持远端取消原调用")


def create_provider_transport(endpoint: ProviderEndpoint) -> ProviderTransport:
    if endpoint.protocol == "openai_chat":
        return OpenAIProviderTransport(endpoint)
    return ProviderTransport(endpoint)
