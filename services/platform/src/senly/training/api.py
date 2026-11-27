from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.training import store
from senly.training.models import (
    AttemptInput,
    AttemptPage,
    AttemptView,
    CourseExplainInput,
    CourseExplainView,
    CoursePage,
    CourseView,
    EnrollmentView,
    ExamView,
    ProgressInput,
)
from senly.training.service import Training, TrainingFailure, TutorAdvisor

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_training(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    position_of: Callable[[UUID], str | None] | None = None,
    tutor_advisor: TutorAdvisor | None = None,
    ensure_tables: bool = False,
) -> Training:
    if not isinstance(engine, Engine):
        raise TypeError("training 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = Training(
        engine, audit, policies, position_of=position_of, tutor_advisor=tutor_advisor
    )
    router = APIRouter()

    @application.exception_handler(TrainingFailure)
    async def training_failure(request: Request, error: TrainingFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code in {502, 503, 501}:
            action = RecoveryAction.CONTACT_OWNER
        envelope = ErrorEnvelope(
            code=error.code,
            request_id=request.state.request_id,
            message=error.message,
            recovery_action=action,
            retryable=False,
            related_refs=[],
        )
        return JSONResponse(envelope.model_dump(mode="json"), status_code=error.status_code)

    def context_for(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None,
        cookie: str | None,
        resource: UUID,
        action: str,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del cookie
        authenticated, context = authorize(request, resource, action, credentials)
        if context.action != action:
            raise TrainingFailure(403, "TRAINING_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/training/courses",
        response_model=CoursePage,
        operation_id="listTrainingCourses",
        openapi_extra={"x-permission": "training.course.read"},
    )
    def list_courses(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=16)] = None,
        position: Annotated[str | None, Query(max_length=200)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> CoursePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "training.course.read"
        )
        return service.list_courses(
            context, status=status, position=position, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/training/courses/{course_id}",
        response_model=CourseView,
        operation_id="getTrainingCourse",
        openapi_extra={"x-permission": "training.course.read"},
    )
    def get_course(
        course_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> CourseView:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.course.read"
        )
        return service.get_course(context, course_id)

    @router.post(
        "/api/v1/training/courses/{course_id}/progress",
        response_model=EnrollmentView,
        operation_id="saveTrainingProgress",
        openapi_extra={"x-permission": "training.progress.write"},
    )
    def save_progress(
        course_id: UUID,
        body: ProgressInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> EnrollmentView:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.progress.write"
        )
        return service.save_progress(context, course_id, body, key)

    @router.get(
        "/api/v1/training/courses/{course_id}/exam",
        response_model=ExamView,
        operation_id="getTrainingExam",
        openapi_extra={"x-permission": "training.course.read"},
    )
    def get_exam(
        course_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ExamView:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.course.read"
        )
        return service.get_exam(context, course_id)

    @router.post(
        "/api/v1/training/courses/{course_id}/attempts",
        response_model=AttemptView,
        status_code=201,
        operation_id="submitTrainingAttempt",
        openapi_extra={"x-permission": "training.attempt.submit"},
    )
    def submit_attempt(
        course_id: UUID,
        body: AttemptInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AttemptView:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.attempt.submit"
        )
        return service.submit_attempt(context, course_id, body, key)

    @router.get(
        "/api/v1/training/courses/{course_id}/attempts",
        response_model=AttemptPage,
        operation_id="listTrainingAttempts",
        openapi_extra={"x-permission": "training.attempt.read"},
    )
    def list_attempts(
        course_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AttemptPage:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.attempt.read"
        )
        return service.list_attempts(context, course_id)

    @router.post(
        "/api/v1/training/courses/{course_id}/explain",
        response_model=CourseExplainView,
        operation_id="explainTrainingCourse",
        openapi_extra={"x-permission": "training.course.read"},
    )
    def explain_course(
        course_id: UUID,
        body: CourseExplainInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> CourseExplainView:
        _, context = context_for(
            request, credentials, cookie, course_id, "training.course.read"
        )
        return service.explain_course(context, course_id, body)

    @router.get(
        "/api/v1/training/attempts/{attempt_id}",
        response_model=AttemptView,
        operation_id="getTrainingAttempt",
        openapi_extra={"x-permission": "training.attempt.read"},
    )
    def get_attempt(
        attempt_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AttemptView:
        _, context = context_for(
            request, credentials, cookie, attempt_id, "training.attempt.read"
        )
        return service.get_attempt(context, attempt_id)

    application.include_router(router)
    return service
