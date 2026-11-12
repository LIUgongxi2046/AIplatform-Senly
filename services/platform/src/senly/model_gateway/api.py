from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse

from senly.contracts.capability_models import ModelCreateInput, ModelPatchInput, ModelView
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import ModelInputError, ModelVersionRequired
from senly.model_gateway.registry import ModelRegistry

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type CollectionAuthority = Callable[[Request, str], TrustedExecutionContext]


def install_model_registry(
    application: FastAPI,
    service: ModelRegistry,
    schemas: SchemaRegistry,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
) -> None:
    @application.exception_handler(ModelInputError)
    async def model_input_error(request: Request, error: ModelInputError) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code=error.code,
                request_id=request.state.request_id,
                message=str(error),
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=error.status_code,
        )

    schemas.require_schema_references(
        [
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelCreateInput",
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPatchInput",
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelView",
        ]
    )
    router = APIRouter(prefix="/api/v1")

    def output(response: Response, model: ModelView) -> ModelView:
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelView", model.model_dump(mode="json")
        )
        response.headers["ETag"] = f'"{model.version}"'
        return model

    @router.post("/models", response_model=ModelView, status_code=201, operation_id="createModel")
    def create_model(
        request: Request,
        response: Response,
        body: ModelCreateInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelView:
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelCreateInput", body.model_dump(mode="json")
        )
        context = collection_authority(request, "model.create")
        return output(response, service.create(context, body, key))

    @router.get("/models/{id}", response_model=ModelView, operation_id="getModel")
    def get_model(
        id: UUID,
        request: Request,
        response: Response,
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> ModelView:
        return output(response, service.get(authorize(request, id, "model.read"), id, revision))

    @router.patch("/models/{id}", response_model=ModelView, operation_id="updateModel")
    def update_model(
        id: UUID,
        request: Request,
        response: Response,
        body: ModelPatchInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected: Annotated[str | None, Header(alias="If-Match", pattern='^"[1-9][0-9]*"$')] = None,
    ) -> ModelView:
        if expected is None:
            raise ModelVersionRequired("模型更新需要当前If-Match版本")
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPatchInput",
            body.model_dump(mode="json", exclude_unset=True),
        )
        model = service.patch(authorize(request, id, "model.update"), id, body, expected[1:-1], key)
        return output(response, model)

    application.include_router(router)
