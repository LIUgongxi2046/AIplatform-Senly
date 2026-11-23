import asyncio
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from anyio import CancelScope
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials
from sse_starlette import EventSourceResponse, JSONServerSentEvent, ServerSentEvent

from senly.contracts.core_models import SessionScope
from senly.contracts.personal_models import (
    NotificationAcknowledgeInput,
    NotificationCreateInput,
    NotificationDeliveryAcknowledgeInput,
    NotificationDeliveryAttemptView,
    NotificationDeliveryReceipt,
    NotificationMessageView,
    NotificationPage,
    NotificationReceiptPage,
    NotificationSettingsView,
)
from senly.identity.application import bearer
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.personal.delivery import WorkbenchDeliveries
from senly.personal.notifications import NotificationService

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]


def install_notification_settings(
    application: FastAPI,
    service: NotificationService,
    authorize: Authorize,
    organization_id: UUID,
    deliveries: WorkbenchDeliveries,
    bind_delivery: Callable[[AuthenticatedIdentity, Callable[[], Any]], Any],
    current_scope: Callable[[Request], SessionScope],
) -> None:
    @application.get("/api/v1/notifications/stream", operation_id="streamNotificationDeliveries")
    def notification_stream(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
        scope_id: UUID | None = None,
        scope_version: Annotated[str | None, Query(pattern=r"^[1-9][0-9]*$")] = None,
    ) -> EventSourceResponse:
        authenticated, context = authorize(
            request, organization_id, "notification.read", credentials
        )
        scope = current_scope(request)
        if (scope_id is not None or scope_version is not None) and (
            scope_id, scope_version
        ) != (scope.scope_id, scope.scope_version):
            raise IdentityFailure(403, "NOTIFICATION_SCOPE_DENIED", "通知连接与当前范围不一致")
        if last_event_id is not None:
            bind_delivery(
                authenticated,
                lambda: deliveries.validate_cursor(
                    authenticated, context, UUID(last_event_id), scope
                ),
            )
        digest, connection_id = bind_delivery(
            authenticated, lambda: deliveries.attach(authenticated, context, scope)
        )

        async def generate() -> AsyncGenerator[ServerSentEvent]:
            seen: set[UUID] = set()
            try:
                yield ServerSentEvent(comment="连接已建立")
                while not await request.is_disconnected():
                    events = await run_in_threadpool(
                        bind_delivery, authenticated,
                        lambda: deliveries.events(authenticated, context, scope, connection_id),
                    )
                    if events is None:
                        return
                    for event in events:
                        if event.attempt_id in seen:
                            continue
                        seen.add(event.attempt_id)
                        yield JSONServerSentEvent(
                            data=event.model_dump(mode="json"), event="notification.delivery",
                            id=str(event.attempt_id),
                        )
                        await run_in_threadpool(
                            bind_delivery, authenticated,
                            lambda attempt=event.attempt_id: deliveries.mark_sent(
                                authenticated, context, attempt
                            ),
                        )
                    await asyncio.sleep(0.25)
            finally:
                with CancelScope(shield=True):
                    try:
                        await run_in_threadpool(
                            bind_delivery, authenticated,
                            lambda: deliveries.abandon(authenticated, context, connection_id),
                        )
                    finally:
                        deliveries.detach(digest, connection_id)

        return EventSourceResponse(
            generate(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        )
    @application.get(
        "/api/v1/notifications", response_model=NotificationPage,
        operation_id="listNotifications",
    )
    def list_notifications(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        kind: str = "NOTIFICATION",
        channel: str | None = None,
        read_state: str | None = None,
        search: Annotated[str | None, Query(max_length=200)] = None,
    ) -> NotificationPage:
        _, context = authorize(request, organization_id, "notification.read", credentials)
        return service.list_messages(context, limit, cursor, kind, channel, read_state, search)

    @application.post(
        "/api/v1/notifications", response_model=NotificationSettingsView,
        status_code=201, operation_id="createNotification",
    )
    def create_notification_settings(
        body: NotificationCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> NotificationSettingsView:
        _, context = authorize(request, organization_id, "notification.create", credentials)
        return service.create_settings(context, body, key)

    @application.post(
        "/api/v1/notifications/{notification_id}/acknowledge",
        response_model=NotificationMessageView,
        operation_id="acknowledgeNotification",
    )
    def acknowledge_notification(
        notification_id: UUID,
        body: NotificationAcknowledgeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        if_match: Annotated[
            str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
        ] = None,
    ) -> NotificationMessageView:
        _, context = authorize(request, organization_id, "notification.acknowledge", credentials)
        version = None if if_match is None else if_match[1:-1]
        return service.acknowledge(context, notification_id, body, key, version)

    @application.get(
        "/api/v1/notifications/{notification_id}/delivery-attempts/{attempt_id}",
        response_model=NotificationDeliveryAttemptView,
        operation_id="readNotificationDeliveryAttempt",
    )
    def notification_delivery_attempt(
        notification_id: UUID,
        attempt_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> NotificationDeliveryAttemptView:
        _, context = authorize(request, organization_id, "notification.read_receipts", credentials)
        return deliveries.read_attempt(context, notification_id, attempt_id)

    @application.post(
        "/api/v1/notifications/{notification_id}/delivery-receipts",
        response_model=NotificationDeliveryReceipt, status_code=201,
        operation_id="acknowledgeNotificationDelivery",
    )
    def notification_delivery_receipt(
        notification_id: UUID,
        body: NotificationDeliveryAcknowledgeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> NotificationDeliveryReceipt:
        received_at = datetime.now(UTC)
        authenticated, context = authorize(
            request, organization_id, "notification.acknowledge", credentials
        )
        scope = current_scope(request)
        return deliveries.acknowledge(
            authenticated, context, notification_id, body, key, received_at, scope
        )

    @application.get(
        "/api/v1/notifications/{notification_id}/receipts",
        response_model=NotificationReceiptPage,
        operation_id="listNotificationReceipts",
    )
    def notification_receipts(
        notification_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> NotificationReceiptPage:
        _, context = authorize(request, organization_id, "notification.read_receipts", credentials)
        return service.list_receipts(context, notification_id, limit, cursor)
