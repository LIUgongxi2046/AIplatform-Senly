from collections.abc import Callable
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request
from senly.assets.revisions import AssetService
from senly.contracts.core_models import StartEvaluationInput, StartEvaluationResult
from senly.contracts.quality_models import (
    EvaluationConfigurationSnapshot,
    EvaluationSamplePage,
    EvaluationView,
    VerificationItemState,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.service import RunService
from sqlalchemy.engine import Connection

from .evaluation import EvaluationService
from .receipts import register_evaluation_receipt


def install_evaluations(
    app: FastAPI, runs: RunService, schemas: SchemaRegistry,
    authorize: Callable[[Request, UUID, str], TrustedExecutionContext],
    authorize_in_transaction: Callable[
        [Request, Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
    ],
    *,
    deadline: timedelta,
    cursors: CursorCodec,
) -> None:
    router = APIRouter(prefix="/api/v1/evaluations")
    register_evaluation_receipt(runs.results)

    def service(request: Request) -> EvaluationService:
        return EvaluationService(runs, AssetService(
            runs.engine, schemas, lambda connection, context, resource, action:
            authorize_in_transaction(request, connection, context, resource, action),
        ), deadline)

    @router.post("", response_model=StartEvaluationResult, status_code=202,
                 operation_id="startEvaluation", openapi_extra={"x-permission": "evaluation.run"})
    def start(
        request: Request, body: StartEvaluationInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128,
                                   pattern=r"\S")],
    ) -> StartEvaluationResult:
        context = authorize(request, body.manifest_id, "evaluation.run")
        return service(request).start(context, body, key)

    @router.get("/{id}/snapshot", response_model=EvaluationConfigurationSnapshot,
                operation_id="getEvaluationSnapshot",
                openapi_extra={"x-permission": "evaluation.read_snapshot"})
    def snapshot(request: Request, id: UUID) -> EvaluationConfigurationSnapshot:
        current = authorize(request, id, "evaluation.read_snapshot")
        return service(request).snapshot(current, id)

    @router.get("/{id}", response_model=EvaluationView, operation_id="getEvaluation",
                openapi_extra={"x-permission": "evaluation.read"})
    def get_evaluation(request: Request, id: UUID) -> EvaluationView:
        current = authorize(request, id, "evaluation.read")
        return service(request).get(current, id)

    @router.get("/{id}/samples", response_model=EvaluationSamplePage,
                operation_id="listEvaluationSamples",
                openapi_extra={"x-permission": "evaluation.read_samples"})
    def samples(
        request: Request, id: UUID, state: VerificationItemState | None = None,
        cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> EvaluationSamplePage:
        current = authorize(request, id, "evaluation.read_samples")
        return service(request).samples(current, id, cursors, state, cursor, limit)

    app.include_router(router)
