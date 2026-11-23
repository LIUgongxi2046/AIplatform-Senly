from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, Request
from pydantic import JsonValue
from senly.contracts.native_models import Method
from starlette.concurrency import run_in_threadpool

from .protocol import NativeProtocol


def create_application(
    protocol: NativeProtocol,
    adapter: Callable[[Callable[[Callable[[], str]], str]], str],
) -> FastAPI:
    coordinator = protocol.coordinator

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            coordinator.invalidate()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.post("/invalidate")
    def invalidate() -> dict[str, bool]:
        coordinator.invalidate()
        return {"invalidated": True}

    @app.post("/native")
    async def native(request: Request, x_native_origin: str = Header()) -> dict[str, Any]:
        payload = await request.json()
        message = protocol.request(payload, x_native_origin)
        session = coordinator.session
        assert session is not None
        result_id = str(uuid4())
        schema_name: str
        result: dict[str, Any]
        if message.method == Method.stopInput:
            result = coordinator.stop(str(message.action_id))
            schema_name = "LocalStopResult"
        elif message.method == Method.getSessionStatus:
            result = {
                "device_session_id": str(session.device_session_id),
                "principal_id": str(session.principal_id),
                "os_session_id": session.os_session_id,
                "status": session.status,
                "certification_ref": None,
                "lease_id": coordinator.lease_id,
            }
            schema_name = "SessionStatusResult"
        elif message.method == Method.subscribeDeviceEvents:
            result = coordinator.subscribe(message.parameters.model_dump()["cursor"])
            schema_name = "SubscriptionResult"
        else:
            raise PermissionError("当前能力尚未具备获准适配器")
        protocol.registry.validate(schema_name, result)
        coordinator.save_result(
            result_id, result, payload["deadline"], authorize=message.method != Method.stopInput
        )
        response: dict[str, JsonValue] = {
            "protocol_version": "1.0.0",
            "message_id": str(message.message_id),
            "device_session_id": str(message.device_session_id),
            "action_id": str(message.action_id),
            "deadline": payload["deadline"],
            "status": "Succeeded",
            "result_schema_ref": "urn:senly:lld:native:1.0.0#/$defs/" + schema_name,
            "result_ref": result_id,
            "error": None,
        }
        protocol.registry.validate("NativeResponse", response)
        return response

    @app.post("/execute")
    async def execute(request: Request, x_command_signature: str = Header()) -> dict[str, Any]:
        return await run_in_threadpool(
            protocol.execute, await request.body(), bytes.fromhex(x_command_signature), adapter
        )

    @app.get("/results/{result_ref}")
    def result(result_ref: str, x_device_session: str = Header()) -> dict[str, Any]:
        return coordinator.read_result(result_ref, x_device_session)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"protocol_version": "1.0.0", "observed_at": datetime.now(UTC).isoformat()}

    @app.get("/events/{subscription_id}")
    def events(subscription_id: str) -> list[dict[str, Any]]:
        result = coordinator.events(subscription_id)
        for event in result:
            protocol.registry.validate("NativeEvent", event)
        return result

    return app
