from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec

from .errors import KnowledgeFailure
from .models import (
    ChunkPage,
    CompilationPage,
    CompilationView,
    CompileInput,
    ConflictPage,
    ConflictResolveInput,
    ConflictView,
    CreateDocumentInput,
    CreateImportInput,
    DocumentPage,
    DocumentStatus,
    DocumentView,
    FavoriteInput,
    ImportPage,
    ImportView,
    IndexInput,
    IndexView,
    KnowledgeScope,
    ParseTaskPage,
    ParseTaskView,
    PermissionInput,
    PermissionView,
    PipelineFormat,
    PipelineInput,
    PipelineView,
    PromoteImportInput,
    ReferencePage,
    RemovalResult,
    RemoveInput,
    RestoreInput,
    ReviewExtractionInput,
    ReviewInput,
    StartParseInput,
    SubmissionPage,
    SubmissionView,
    SubmitInput,
    UpdateDocumentInput,
    VersionPage,
    WithdrawInput,
)
from .service import KnowledgeService

type Authority = Callable[[Request, str], TrustedExecutionContext]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


def install_knowledge(
    application: FastAPI,
    service: KnowledgeService,
    authority: Authority,
    cursors: CursorCodec,
) -> None:
    @application.exception_handler(KnowledgeFailure)
    async def knowledge_error(request: Request, error: KnowledgeFailure) -> JSONResponse:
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

    router = APIRouter(prefix="/api/v1/knowledge")

    def bound(request: Request, action: str) -> KnowledgeService:
        return KnowledgeService(
            service.engine,
            lambda: authority(request, action),
            service.audit,
            service.permissions,
        )

    @router.get("/documents", response_model=DocumentPage, operation_id="listKnowledge")
    def list_documents(
        request: Request,
        response: Response,
        scope: KnowledgeScope | None = None,
        status: DocumentStatus | None = None,
        category: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
        query: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        mine: bool = False,
        favorites: bool = False,
        contributed: bool = False,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> DocumentPage:
        return bound(request, "knowledge.read").list_documents(
            scope=scope,
            status=None if status is None else status.value,
            category=category,
            query=query,
            mine=mine,
            favorites=favorites,
            contributed=contributed,
            cursor=cursor,
            limit=limit,
        )

    @router.post(
        "/documents", response_model=DocumentView, status_code=201, operation_id="createKnowledge"
    )
    def create_document(
        request: Request, body: CreateDocumentInput, key: IdempotencyKey
    ) -> DocumentView:
        return bound(request, "knowledge.write").create_document(body, key)

    @router.get("/documents/{id}", response_model=DocumentView, operation_id="getKnowledge")
    def get_document(request: Request, id: UUID) -> DocumentView:
        return bound(request, "knowledge.read").get_document(id)

    @router.patch("/documents/{id}", response_model=DocumentView, operation_id="updateKnowledge")
    def update_document(
        request: Request, id: UUID, body: UpdateDocumentInput, key: IdempotencyKey
    ) -> DocumentView:
        return bound(request, "knowledge.write").update_document(id, body, key)

    @router.post(
        "/documents/{id}/submit",
        response_model=SubmissionView,
        status_code=202,
        operation_id="submitKnowledge",
    )
    def submit_document(
        request: Request, id: UUID, body: SubmitInput, key: IdempotencyKey
    ) -> SubmissionView:
        return bound(request, "knowledge.write").submit_document(id, body, key)

    @router.post(
        "/documents/{id}/revoke",
        response_model=RemovalResult,
        operation_id="revokeKnowledge",
    )
    def revoke_document(
        request: Request, id: UUID, body: RemoveInput, key: IdempotencyKey
    ) -> RemovalResult:
        return bound(request, "knowledge.publish").revoke(id, body, key)

    @router.post(
        "/documents/{id}/remove",
        response_model=RemovalResult,
        operation_id="removeKnowledge",
    )
    def remove_document(
        request: Request, id: UUID, body: RemoveInput, key: IdempotencyKey
    ) -> RemovalResult:
        return bound(request, "knowledge.publish").remove(id, body, key)

    @router.post(
        "/documents/{id}/restore",
        response_model=DocumentView,
        operation_id="restoreKnowledge",
    )
    def restore_document(
        request: Request, id: UUID, body: RestoreInput, key: IdempotencyKey
    ) -> DocumentView:
        return bound(request, "knowledge.publish").restore(id, body, key)

    @router.get(
        "/documents/{id}/versions", response_model=VersionPage, operation_id="listKnowledgeVersions"
    )
    def list_versions(request: Request, id: UUID) -> VersionPage:
        return bound(request, "knowledge.read").list_versions(id)

    @router.get(
        "/documents/{id}/versions/{version}",
        response_model=DocumentView,
        operation_id="getKnowledgeVersion",
    )
    def get_version(
        request: Request,
        id: UUID,
        version: Annotated[str, Path(pattern="^[1-9][0-9]*$")],
    ) -> DocumentView:
        return bound(request, "knowledge.read").get_document_version(id, version)

    @router.get(
        "/documents/{id}/chunks", response_model=ChunkPage, operation_id="listKnowledgeChunks"
    )
    def list_chunks(
        request: Request,
        id: UUID,
        doc_version: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> ChunkPage:
        return bound(request, "knowledge.read").list_chunks(id, doc_version)

    @router.get(
        "/documents/{id}/index", response_model=IndexView, operation_id="getKnowledgeIndex"
    )
    def get_index(request: Request, id: UUID) -> IndexView:
        return bound(request, "knowledge.read").get_index(id)

    @router.post(
        "/documents/{id}/index", response_model=IndexView, operation_id="rebuildKnowledgeIndex"
    )
    def rebuild_index(
        request: Request, id: UUID, body: IndexInput, key: IdempotencyKey
    ) -> IndexView:
        return bound(request, "knowledge.write").rebuild_index(id, body, key)

    @router.get(
        "/documents/{id}/permissions",
        response_model=PermissionView,
        operation_id="getKnowledgePermissions",
    )
    def get_permissions(request: Request, id: UUID) -> PermissionView:
        return bound(request, "knowledge.read").get_permissions(id)

    @router.post(
        "/documents/{id}/permissions",
        response_model=PermissionView,
        operation_id="updateKnowledgePermissions",
    )
    def update_permissions(
        request: Request, id: UUID, body: PermissionInput, key: IdempotencyKey
    ) -> PermissionView:
        return bound(request, "knowledge.publish").update_permissions(id, body, key)
    @router.get(
        "/documents/{id}/references",
        response_model=ReferencePage,
        operation_id="listKnowledgeReferences",
    )
    def list_references(request: Request, id: UUID) -> ReferencePage:
        return bound(request, "knowledge.read").list_references(id)

    @router.get(
        "/documents/{id}/pipeline", response_model=PipelineView, operation_id="getKnowledgePipeline"
    )
    def get_pipeline(request: Request, id: UUID) -> PipelineView:
        return bound(request, "knowledge.read").get_pipeline(id)

    @router.post(
        "/documents/{id}/pipeline",
        response_model=PipelineView,
        operation_id="saveKnowledgePipeline",
    )
    def save_pipeline(
        request: Request, id: UUID, body: PipelineInput, key: IdempotencyKey
    ) -> PipelineView:
        return bound(request, "knowledge.write").save_pipeline(id, body, key)

    @router.get(
        "/documents/{id}/compilations",
        response_model=CompilationPage,
        operation_id="listKnowledgeCompilations",
    )
    def list_compilations(
        request: Request,
        id: UUID,
        format: PipelineFormat | None = None,
    ) -> CompilationPage:
        return bound(request, "knowledge.read").list_compilations(id, format)

    @router.post(
        "/documents/{id}/compile",
        response_model=CompilationView,
        status_code=201,
        operation_id="compileKnowledge",
    )
    def compile_document(
        request: Request, id: UUID, body: CompileInput, key: IdempotencyKey
    ) -> CompilationView:
        return bound(request, "knowledge.write").compile_document(id, body, key)
    @router.post(
        "/favorites",
        response_model=DocumentView,
        status_code=201,
        operation_id="favoriteKnowledge",
    )
    def add_favorite(request: Request, body: FavoriteInput) -> DocumentView:
        return bound(request, "knowledge.read").add_favorite(body)

    @router.post(
        "/favorites/{id}/remove", response_model=DocumentView, operation_id="unfavoriteKnowledge"
    )
    def remove_favorite(request: Request, id: UUID) -> DocumentView:
        return bound(request, "knowledge.read").remove_favorite(id)

    @router.get(
        "/submissions", response_model=SubmissionPage, operation_id="listKnowledgeSubmissions"
    )
    def list_submissions(
        request: Request,
        status: Annotated[str | None, Query(max_length=24)] = None,
        category: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
        query: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> SubmissionPage:
        return bound(request, "knowledge.read").list_submissions(
            review=False,
            status=status,
            category=category,
            query=query,
            limit=limit,
            cursor=cursor,
            cursors=cursors,
        )

    @router.get(
        "/review-queue", response_model=SubmissionPage, operation_id="listKnowledgeReviewQueue"
    )
    def review_queue(
        request: Request,
        status: Annotated[str | None, Query(max_length=24)] = None,
        category: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
        query: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> SubmissionPage:
        return bound(request, "knowledge.review").list_submissions(
            review=True,
            status=status,
            category=category,
            query=query,
            limit=limit,
            cursor=cursor,
            cursors=cursors,
        )

    @router.get(
        "/submissions/{id}", response_model=SubmissionView, operation_id="getKnowledgeSubmission"
    )
    def get_submission(request: Request, id: UUID) -> SubmissionView:
        return bound(request, "knowledge.read").get_submission(id)

    @router.get(
        "/review-queue/{id}",
        response_model=SubmissionView,
        operation_id="getKnowledgeReview",
    )
    def get_review(request: Request, id: UUID) -> SubmissionView:
        return bound(request, "knowledge.review").get_submission(id, review=True)

    @router.post(
        "/submissions/{id}/withdraw",
        response_model=SubmissionView,
        operation_id="withdrawKnowledgeSubmission",
    )
    def withdraw_submission(
        request: Request, id: UUID, body: WithdrawInput, key: IdempotencyKey
    ) -> SubmissionView:
        return bound(request, "knowledge.write").withdraw_submission(id, body, key)

    @router.post(
        "/submissions/{id}/review",
        response_model=SubmissionView,
        operation_id="reviewKnowledgeSubmission",
    )
    def review_submission(
        request: Request, id: UUID, body: ReviewInput, key: IdempotencyKey
    ) -> SubmissionView:
        return bound(request, "knowledge.review").review_submission(id, body, key)

    @router.get("/imports", response_model=ImportPage, operation_id="listKnowledgeImports")
    def list_imports(request: Request) -> ImportPage:
        return bound(request, "knowledge.read").list_imports()

    @router.post(
        "/imports", response_model=ImportView, status_code=201, operation_id="createKnowledgeImport"
    )
    def create_import(
        request: Request, body: CreateImportInput, key: IdempotencyKey
    ) -> ImportView:
        return bound(request, "knowledge.write").create_import(body, key)

    @router.get("/imports/{id}", response_model=ImportView, operation_id="getKnowledgeImport")
    def get_import(request: Request, id: UUID) -> ImportView:
        return bound(request, "knowledge.read").get_import(id)

    @router.get(
        "/imports/{id}/parse-tasks",
        response_model=ParseTaskPage,
        operation_id="listKnowledgeParseTasks",
    )
    def list_parse_tasks(request: Request, id: UUID) -> ParseTaskPage:
        return bound(request, "knowledge.read").list_parse_tasks(id)

    @router.post(
        "/imports/{id}/parse",
        response_model=ParseTaskView,
        status_code=202,
        operation_id="startKnowledgeParse",
    )
    def start_parse(
        request: Request, id: UUID, body: StartParseInput, key: IdempotencyKey
    ) -> ParseTaskView:
        return bound(request, "knowledge.write").start_parse(id, body, key)

    @router.post(
        "/imports/{id}/extraction",
        response_model=ImportView,
        operation_id="reviewKnowledgeExtraction",
    )
    def review_extraction(
        request: Request, id: UUID, body: ReviewExtractionInput, key: IdempotencyKey
    ) -> ImportView:
        return bound(request, "knowledge.write").review_extraction(id, body, key)

    @router.post(
        "/imports/{id}/document",
        response_model=DocumentView,
        status_code=201,
        operation_id="promoteKnowledgeImport",
    )
    def promote_import(
        request: Request, id: UUID, body: PromoteImportInput, key: IdempotencyKey
    ) -> DocumentView:
        return bound(request, "knowledge.write").promote_import(id, body, key)

    @router.get(
        "/parse-tasks", response_model=ParseTaskPage, operation_id="listKnowledgeParseQueue"
    )
    def parse_queue(request: Request) -> ParseTaskPage:
        return bound(request, "knowledge.read").list_parse_tasks(None)

    @router.post(
        "/parse-tasks/{id}/cancel",
        response_model=ParseTaskView,
        operation_id="cancelKnowledgeParse",
    )
    def cancel_parse(request: Request, id: UUID, key: IdempotencyKey) -> ParseTaskView:
        return bound(request, "knowledge.write").cancel_parse(id, key)

    @router.get("/conflicts", response_model=ConflictPage, operation_id="listKnowledgeConflicts")
    def list_conflicts(request: Request) -> ConflictPage:
        return bound(request, "knowledge.read").list_conflicts()

    @router.post(
        "/conflicts/{id}/resolve",
        response_model=ConflictView,
        operation_id="resolveKnowledgeConflict",
    )
    def resolve_conflict(
        request: Request, id: UUID, body: ConflictResolveInput, key: IdempotencyKey
    ) -> ConflictView:
        return bound(request, "knowledge.write").resolve_conflict(id, body, key)

    @router.get("/summary", response_model=DocumentPage, operation_id="getKnowledgeSummary")
    def summary(request: Request) -> DocumentPage:
        return bound(request, "knowledge.read").list_documents(
            scope=None,
            status=None,
            category=None,
            query=None,
            mine=False,
            favorites=False,
            contributed=False,
            cursor=None,
            limit=1,
        )

    application.include_router(router)
