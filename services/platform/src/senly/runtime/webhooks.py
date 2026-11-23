import hashlib
import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Header, Query, Request, Response, Security
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, SecretStr, TypeAdapter
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping
from starlette.concurrency import run_in_threadpool

from senly.catalog.launch import PublishedWorkflowRuns
from senly.contracts.core_models import Kind
from senly.contracts.models import CreateRunRequest, RunView
from senly.contracts.workflow_trigger_models import (
    PluginTriggerDraft,
    WebhookTriggerDraft,
    WorkflowPlugin,
)
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretProvider
from senly.identity.service import IdentityService

from .admission import Admission
from .errors import IdempotencyConflict
from .feishu_message import (
    FEISHU_MESSAGE_EVENT,
    FeishuAcknowledgement,
    FeishuChallenge,
    FeishuEncryptedBody,
    FeishuMessageDelivery,
    FeishuMessageSource,
    verify_feishu_signature,
)
from .github_push import GitHubPingPayload, GitHubPushPayload, GitHubPushSource
from .results import RunScope, set_scope
from .schema_debug import SchemaDebug
from .service import RunService
from .trigger_events import (
    PluginEvent,
    TriggerPublication,
    TriggerRunEvent,
    WebhookEvent,
    lock_trigger_state,
    trigger_enabled,
)
from .wecom_message import (
    WECOM_APPROVAL_EVENT,
    WECOM_MESSAGE_EVENT,
    WeComApprovalNotice,
    WeComApprovalSource,
    WeComChallengeQuery,
    WeComCredentials,
    WeComMessage,
    WeComMessageSource,
    WeComSignature,
    WeComSource,
    wecom_field,
    wecom_xml,
)
from .workflow_debug import WorkflowDebugPlan


def catalog_webhook_id(application_id: UUID, name: str) -> UUID:
    return uuid5(application_id, f"workflow/webhook/{name.casefold()}")


def catalog_plugin_id(application_id: UUID, name: str) -> UUID:
    return uuid5(application_id, f"workflow/plugin/{name.casefold()}")


@dataclass(frozen=True)
class CatalogWebhookPublication:
    application_id: UUID
    manifest_id: UUID
    name: str
    path: str
    trigger: TriggerPublication


@dataclass(frozen=True)
class CatalogPluginPublication:
    application_id: UUID
    manifest_id: UUID
    name: str
    plugin: WorkflowPlugin
    event: str
    trigger: TriggerPublication


@dataclass(frozen=True)
class PublishedWebhook:
    environment_id: UUID
    organization_id: UUID
    purpose: str
    admission: Admission | CatalogWebhookPublication | CatalogPluginPublication
    credential_ref: UUID
    max_body_bytes: int
    signature_window: timedelta
    run_timeout: timedelta
    delegation_id: UUID | None = None
    github_push: GitHubPushSource | None = None
    feishu_message: FeishuMessageSource | None = None
    wecom_message: WeComMessageSource | None = None
    wecom_approval: WeComApprovalSource | None = None

    @property
    def secret_purpose(self) -> str:
        if isinstance(self.admission, CatalogPluginPublication):
            return "plugin.verify"
        return "webhook.verify"

    def trigger(self, trigger_id: UUID) -> TriggerPublication:
        admission = self.admission
        trigger = admission.trigger
        if trigger is None or trigger_id != trigger.trigger_id:
            raise PermissionError("当前触发器发布不可用")
        if isinstance(admission, CatalogWebhookPublication):
            expected = catalog_webhook_id(admission.application_id, admission.name)
            if (trigger_id, trigger.node_key) != (expected, f"trigger-webhook:{expected}"):
                raise PermissionError("Webhook 编号与发布声明不一致")
        elif isinstance(admission, CatalogPluginPublication):
            expected = catalog_plugin_id(admission.application_id, admission.name)
            if (trigger_id, trigger.node_key) != (expected, f"trigger-plugin:{expected}"):
                raise PermissionError("插件触发编号与发布声明不一致")
        else:
            admission.document()
        return trigger


@dataclass(frozen=True)
class WebhookReceipt:
    event_id: UUID
    run: RunView
    replayed: bool


class WebhookReceiver:
    def __init__(
        self, runs: RunService, identity: IdentityService, secrets: SecretProvider,
        publication_for: Callable[[UUID], PublishedWebhook], *, workflow: SchemaDebug | None = None,
        provider_executor: Callable[[UUID], AuthenticatedIdentity | None] | None = None,
    ) -> None:
        if not isinstance(identity.store, PostgresIdentityStore):
            raise ValueError("Webhook 需要持久身份及当前事务授权")
        if (runs.mode, identity.settings.mode) != (secrets.mode, secrets.mode):
            raise ValueError("Webhook 环境模式与身份或密钥来源不一致")
        self.runs = runs
        self.identity = identity
        self.store = identity.store
        self.secrets = secrets
        self.publication_for = publication_for
        if workflow is not None and workflow.runtime is not runs:
            raise ValueError("Webhook 工作流需要使用原运行服务")
        self.workflow = workflow if workflow is not None else SchemaDebug(runs)
        self.provider_executor = provider_executor

    def receive(
        self, trigger_id: UUID, service_identity: AuthenticatedIdentity,
        body: bytes, signature: str,
    ) -> WebhookReceipt:
        release = self.publication_for(trigger_id)
        trigger = release.trigger(trigger_id)
        admission = release.admission
        self._verify_signature(
            release, body, signature, release.credential_ref, release.secret_purpose,
        )
        event: WebhookEvent
        if isinstance(admission, CatalogPluginPublication):
            plugin_event = PluginEvent.model_validate_json(body)
            if (plugin_event.plugin, plugin_event.event) != (admission.plugin, admission.event):
                raise PermissionError("插件或事件名称与服务配置不一致")
            event = plugin_event
        else:
            event = WebhookEvent.model_validate_json(body)
        digest = hashlib.sha256(body).hexdigest()
        return self._persist(release, trigger, service_identity, event, digest)

    def receive_github(
        self, trigger_id: UUID, body: bytes, signature: str, event_name: str,
    ) -> WebhookReceipt | None:
        release = self.publication_for(trigger_id)
        trigger = release.trigger(trigger_id)
        source = release.github_push
        admission = release.admission
        if (
            source is None or self.provider_executor is None
            or not isinstance(admission, CatalogPluginPublication)
            or (admission.plugin, admission.event) != ("GitHub", "push")
        ):
            raise LookupError("当前发布没有登记 GitHub push 回调")
        prefix, _, signature_hex = signature.partition("=")
        if prefix != "sha256":
            raise PermissionError("GitHub 投递签名无效")
        self._verify_signature(release, body, signature_hex, source.credential_ref, "github.verify")
        if event_name == "ping":
            ping = GitHubPingPayload.model_validate_json(body)
            if ping.repository.id != source.repository_id or ping.hook.id != ping.hook_id:
                raise PermissionError("GitHub 登记仓库或 Webhook 编号不一致")
            return None
        if event_name != "push":
            raise PermissionError("GitHub 投递事件与订阅不一致")
        payload = GitHubPushPayload.model_validate_json(body)
        if payload.repository.id != source.repository_id:
            raise PermissionError("GitHub 投递仓库与订阅不一致")
        executor = self.provider_executor(trigger.executor_id)
        if executor is None:
            raise PermissionError("GitHub 投递的执行服务不可用")
        digest = hashlib.sha256(body).hexdigest()
        event = PluginEvent(
            trigger_id=trigger_id, trigger_revision=trigger.revision,
            source_system_id=trigger.source_system_id, external_event_id=f"github:sha256:{digest}",
            nonce=f"github:{trigger_id}:{digest}", sent_at=datetime.now(UTC),
            source_object_id=str(payload.repository.id), source_object_version=payload.after,
            payload=payload.variables(source), plugin="GitHub", event="push",
        )
        return self._persist(release, trigger, executor, event, digest)

    def receive_feishu(
        self, trigger_id: UUID, body: bytes, signature: str | None,
        timestamp: str | None, nonce: str | None,
    ) -> FeishuAcknowledgement:
        release = self.publication_for(trigger_id)
        trigger = release.trigger(trigger_id)
        source = release.feishu_message
        admission = release.admission
        if (
            source is None or self.provider_executor is None
            or not isinstance(admission, CatalogPluginPublication)
            or (admission.plugin, admission.event) != ("飞书", FEISHU_MESSAGE_EVENT)
        ):
            raise LookupError("当前发布没有登记飞书接收消息回调")
        self._validate_delivery(release, body)
        key = self._event_secret(release, source.encrypt_key_ref, "feishu.encrypt")
        sent_at = None
        if signature is not None and timestamp is not None and nonce is not None:
            sent_at = verify_feishu_signature(
                body, key, timestamp, nonce, signature, release.signature_window,
            )
        elif (signature, timestamp, nonce) != (None, None, None):
            raise PermissionError("飞书请求签名请求头不完整")
        plaintext = FeishuEncryptedBody.model_validate_json(body).decrypt(key)
        if sent_at is None:
            challenge = FeishuChallenge.model_validate_json(plaintext)
            token = self._event_secret(release, source.verification_token_ref, "feishu.challenge")
            challenge.verify(token)
            return FeishuAcknowledgement(challenge=challenge.challenge)
        delivery = FeishuMessageDelivery.model_validate_json(plaintext)
        if (delivery.header.app_id, delivery.header.tenant_key) != (
            source.app_id, source.tenant_key,
        ):
            raise PermissionError("飞书应用或租户与订阅不一致")
        executor = self.provider_executor(trigger.executor_id)
        if executor is None:
            raise PermissionError("飞书投递的执行服务不可用")
        message = delivery.event.message
        event_id = delivery.header.event_id
        event = PluginEvent(
            trigger_id=trigger_id, trigger_revision=trigger.revision,
            source_system_id=trigger.source_system_id, external_event_id=f"feishu:{event_id}",
            nonce=hashlib.sha256(f"feishu:{trigger_id}:{event_id}".encode()).hexdigest(),
            sent_at=sent_at, source_object_id=message.message_id,
            source_object_version=message.create_time, payload=delivery.variables(source),
            plugin="飞书", event=FEISHU_MESSAGE_EVENT,
        )
        self._persist(release, trigger, executor, event, hashlib.sha256(plaintext).hexdigest())
        return FeishuAcknowledgement()

    def _wecom_source(
        self, trigger_id: UUID,
    ) -> tuple[
        PublishedWebhook, CatalogPluginPublication, WeComMessageSource | WeComApprovalSource,
    ]:
        release = self.publication_for(trigger_id)
        release.trigger(trigger_id)
        admission = release.admission
        if isinstance(admission, CatalogPluginPublication) and admission.plugin == "企业微信":
            if admission.event == WECOM_MESSAGE_EVENT and release.wecom_message is not None:
                return release, admission, release.wecom_message
            if admission.event == WECOM_APPROVAL_EVENT and release.wecom_approval is not None:
                return release, admission, release.wecom_approval
        raise LookupError("当前发布没有登记企业微信回调")

    def _wecom_credentials(
        self, release: PublishedWebhook, source: WeComSource,
    ) -> WeComCredentials:
        return WeComCredentials.from_values(
            self._event_secret(release, source.encrypt_key_ref, "wecom.encrypt"),
            self._event_secret(release, source.token_ref, "wecom.verify"),
        )

    def verify_wecom_url(self, trigger_id: UUID, query: WeComChallengeQuery) -> bytes:
        release, _, source = self._wecom_source(trigger_id)
        self._validate_delivery(release, query.echostr.encode("utf-8"))
        credentials = self._wecom_credentials(release, source)
        challenge, _ = credentials.open(
            query.echostr, query, source.corp_id, release.signature_window,
        )
        if re.fullmatch(rb"[A-Za-z0-9_-]{1,256}", challenge) is None:
            raise ValueError("企业微信地址校验串无效")
        return challenge

    def receive_wecom(self, trigger_id: UUID, body: bytes, signature: WeComSignature) -> None:
        release, admission, source = self._wecom_source(trigger_id)
        trigger = admission.trigger
        self._validate_delivery(release, body)
        credentials = self._wecom_credentials(release, source)
        ciphertext = wecom_field(wecom_xml(body), "Encrypt")
        plaintext, sent_at = credentials.open(
            ciphertext, signature, source.corp_id, release.signature_window,
        )
        if isinstance(source, WeComApprovalSource):
            approval = WeComApprovalNotice.from_xml(plaintext)
            if (approval.corp_id, approval.agent_id, approval.template_id) != (
                source.corp_id, source.agent_id, source.template_id,
            ):
                raise PermissionError("企业微信审批的企业、应用或模板与订阅不一致")
            if (approval.approval_status, approval.change_event) not in {("2", "2"), ("3", "3")}:
                return
            object_id, version = approval.approval_number, approval.created_at
            event_key = f"wecom-approval:{source.agent_id}:{object_id}"
            variables = approval.variables(source)
        else:
            message = WeComMessage.from_xml(plaintext)
            if (message.corp_id, message.agent_id) != (source.corp_id, source.agent_id):
                raise PermissionError("企业微信消息的企业或应用与订阅不一致")
            object_id, version = message.message_id, message.created_at
            event_key = f"wecom:{source.agent_id}:{object_id}"
            variables = message.variables(source)
        if self.provider_executor is None:
            raise PermissionError("企业微信投递的执行服务不可用")
        executor = self.provider_executor(trigger.executor_id)
        if executor is None:
            raise PermissionError("企业微信投递的执行服务不可用")
        event = PluginEvent(
            trigger_id=trigger_id, trigger_revision=trigger.revision,
            source_system_id=trigger.source_system_id, external_event_id=event_key,
            nonce=hashlib.sha256(f"{trigger_id}:{event_key}".encode()).hexdigest(),
            sent_at=sent_at, source_object_id=object_id,
            source_object_version=version, payload=variables,
            plugin=admission.plugin, event=admission.event,
        )
        self._persist(release, trigger, executor, event, hashlib.sha256(plaintext).hexdigest())

    def _validate_delivery(self, release: PublishedWebhook, body: bytes) -> None:
        if release.environment_id != self.identity.settings.environment_id:
            raise PermissionError("事件发布超出当前身份环境")
        if release.signature_window <= timedelta() or release.run_timeout <= timedelta():
            raise ValueError("事件发布的时间限制无效")
        if not 0 < len(body) <= release.max_body_bytes:
            raise ValueError("Webhook 正文超出发布限制")

    def _event_secret(self, release: PublishedWebhook, credential_ref: UUID, purpose: str) -> str:
        secret = self.secrets.resolve(credential_ref, release.environment_id, purpose)
        if secret.credential_ref != credential_ref:
            raise PermissionError("Webhook 密钥引用与当前发布不一致")
        return secret.value.get_secret_value()

    def _verify_signature(
        self, release: PublishedWebhook, body: bytes, signature: str,
        credential_ref: UUID, purpose: str,
    ) -> None:
        self._validate_delivery(release, body)
        if re.fullmatch(r"[a-f0-9]{64}", signature) is None:
            raise PermissionError("Webhook 正文签名无效")
        secret = self._event_secret(release, credential_ref, purpose)
        expected = hmac.digest(secret.encode("utf-8"), body, "sha256")
        if not hmac.compare_digest(expected, bytes.fromhex(signature)):
            raise PermissionError("Webhook 正文签名无效")

    def _persist(
        self, release: PublishedWebhook, trigger: TriggerPublication,
        service_identity: AuthenticatedIdentity, event: WebhookEvent, digest: str,
    ) -> WebhookReceipt:
        actor = self.identity.read_current(service_identity)
        if (actor.principal.kind, actor.principal.principal_id) != (
            Kind.SERVICE, trigger.executor_id,
        ):
            raise PermissionError("Webhook 需要发布绑定的可信服务身份")
        trigger_id = trigger.trigger_id
        admission = release.admission
        now = datetime.now(UTC)
        if (event.trigger_id, event.trigger_revision, event.source_system_id) != (
            trigger.trigger_id, trigger.revision, trigger.source_system_id,
        ) or abs(now - event.sent_at) > release.signature_window:
            raise PermissionError("Webhook 超出发布的来源、版本或有效时间")
        self.runs.results.registry.validate_reference(trigger.event_schema_ref, event.payload)
        context = self.identity.authorize(service_identity, AccessRequest(
            environment_id=release.environment_id, organization_id=release.organization_id,
            resource_id=release.admission.application_id, action="application.run",
            purpose=release.purpose, delegation_id=release.delegation_id,
        ))
        event_id, run_id = uuid4(), uuid4()
        scope = RunScope(release.environment_id, release.organization_id, run_id)
        values = {
            **scope.parameters(), "event_id": event_id, "trigger_id": trigger_id,
            "revision": trigger.revision, "source": trigger.source_system_id,
            "external_id": event.external_event_id, "nonce": event.nonce, "digest": digest,
        }
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            lock_trigger_state(
                connection, scope.environment_id, scope.organization_id,
                release.admission.application_id, trigger.node_key,
            )
            require_current_authorization(
                connection, self.store, self.identity, context, context.resource_id, context.action,
                restricted_locks=True, authenticated_identity=service_identity,
            )
            if self.publication_for(trigger_id) != release or (
                abs(datetime.now(UTC) - event.sent_at) > release.signature_window
            ):
                raise PermissionError("Webhook 发布或有效时间已经变化")
            if isinstance(admission, Admission) and connection.scalar(text("""
                SELECT EXISTS(SELECT 1 FROM catalog.release_manifest
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND manifest_id=:manifest_id)
            """), {**values, "manifest_id": admission.manifest_id}):
                raise PermissionError("目录发布的 Webhook 需要绑定已发布声明")
            recorded = connection.execute(text("""
                SELECT event_id,run_id,body_digest,document FROM runtime.trigger_event
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND trigger_id=:trigger_id AND trigger_revision=:revision
                  AND external_event_id=:external_id
            """), values).one_or_none()
            if recorded is not None:
                previous = TriggerRunEvent.model_validate(recorded.document)
                if recorded.body_digest != digest or previous.publication != trigger or (
                    previous.manifest_id, previous.application_id, previous.initiator_id,
                    previous.purpose,
                ) != (
                    release.admission.manifest_id, context.resource_id, context.initiator_id,
                    context.purpose,
                ):
                    raise IdempotencyConflict("原触发事件已绑定不同正文或发布")
                if not isinstance(admission, Admission):
                    run = self._catalog_run(
                        connection, release, admission, context, service_identity, previous,
                        replay=True,
                    )
                else:
                    original_scope = RunScope(
                        scope.environment_id, scope.organization_id, recorded.run_id,
                    )
                    run = self.runs.stream.snapshot(connection, original_scope).run
                return WebhookReceipt(recorded.event_id, run, True)
            if not trigger_enabled(
                connection, scope.environment_id, scope.organization_id,
                release.admission.application_id, trigger.node_key,
            ):
                raise PermissionError("当前触发器已经停用")
            accepted = TriggerRunEvent(
                event_id=event_id, run_id=run_id, application_id=context.resource_id,
                manifest_id=release.admission.manifest_id, initiator_id=context.initiator_id,
                purpose=release.purpose, publication=trigger, event=event, received_at=now,
            )
            inserted = connection.execute(text("""
                INSERT INTO runtime.trigger_event(environment_id,organization_id,event_id,run_id,
                    trigger_id,trigger_revision,source_system_id,external_event_id,nonce,
                    body_digest,document)
                VALUES(:environment_id,:organization_id,:event_id,:run_id,:trigger_id,:revision,
                    :source,:external_id,:nonce,:digest,:document)
                ON CONFLICT DO NOTHING RETURNING event_id
            """).bindparams(bindparam("document", type_=JSONB)), {
                **values, "document": accepted.model_dump(mode="json"),
            }).scalar_one_or_none()
            if inserted is None:
                raise IdempotencyConflict("Webhook 原随机标识或事件编号已被使用")
            if not isinstance(admission, Admission):
                run = self._catalog_run(
                    connection, release, admission, context, service_identity, accepted,
                    replay=False,
                )
                return WebhookReceipt(event_id, run, False)
            request = self._request(release, accepted)
            run = self.runs.create(
                context, request, "trigger:" + str(event_id), connection=connection,
                trigger_admission=admission,
            )
            run = self.runs.activate(
                scope, int(run.version), authorized=True, connection=connection,
            )
            return WebhookReceipt(event_id, run, False)

    @staticmethod
    def _request(release: PublishedWebhook, accepted: TriggerRunEvent) -> CreateRunRequest:
        return CreateRunRequest.model_validate({
            "application_id": accepted.application_id, "manifest_id": accepted.manifest_id,
            "deadline_at": accepted.received_at + release.run_timeout, "purpose": accepted.purpose,
            "input": {
                "text": "", "resource_ids": [], "variables": {},
                "source_event_id": accepted.event_id,
            },
        })

    def _catalog_run(
        self, connection: Connection, release: PublishedWebhook,
        admission: CatalogWebhookPublication | CatalogPluginPublication,
        context: TrustedExecutionContext,
        executor: AuthenticatedIdentity, event: TriggerRunEvent,
        *, replay: bool,
    ) -> RunView:
        def verify(original: RowMapping, plan: WorkflowDebugPlan) -> None:
            plugin = isinstance(admission, CatalogPluginPublication)
            kind = "PLUGIN" if plugin else "WEBHOOK"
            declaration = next((
                item for item in original["definition"].get("workflow_triggers", [])
                if item["name"] == admission.name and item["kind"] == kind
            ), None)
            if declaration is None or str(original["revision"]) != admission.trigger.revision:
                raise PermissionError("事件触发器发布声明或修订不一致")
            if isinstance(admission, CatalogPluginPublication):
                registered = PluginTriggerDraft.model_validate(declaration)
                if not registered.enabled or (registered.plugin, registered.event) != (
                    admission.plugin, admission.event,
                ):
                    raise PermissionError("插件、事件或启用状态与发布声明不一致")
            else:
                registered = WebhookTriggerDraft.model_validate(declaration)
                if not registered.enabled or registered.path != admission.path:
                    raise PermissionError("Webhook 路径或启用状态与发布声明不一致")
            graph = plan.source.workflow
            if graph is None or not any(
                variable.scope == "ENVIRONMENT" and variable.type == "secret"
                and variable.name == registered.credential_variable
                and variable.credential_ref == str(release.credential_ref)
                for variable in graph.variables
            ):
                raise PermissionError("事件认证凭证与发布工作流不一致")

        return PublishedWorkflowRuns.submit_triggered(
            self.workflow, self.identity, connection, context, executor, admission.trigger,
            self._request(release, event), replay=replay, validate_release=verify,
        )


class WebhookReceiptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    run_id: UUID
    replayed: bool


def webhook_router(receiver: WebhookReceiver) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    service_token = HTTPBearer(scheme_name="webhookService", auto_error=False, bearerFormat="JWT")

    async def read_body(
        request: Request, trigger_id: UUID, content_types: tuple[str, ...] = ("application/json",),
    ) -> bytes:
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type not in content_types:
            raise ValueError("Webhook 请求正文类型与发布入口不一致")
        limit = receiver.publication_for(trigger_id).max_body_bytes
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise ValueError("Webhook 正文超出发布限制")
            body.extend(chunk)
        return bytes(body)

    @router.post(
        "/triggers/{trigger_id}/events", status_code=202,
        response_model=WebhookReceiptView, operation_id="receiveTriggerEvent",
        openapi_extra={"requestBody": {"required": True, "content": {
            "application/json": {"schema": TypeAdapter(WebhookEvent | PluginEvent).json_schema()},
        }}},
    )
    async def receive(
        trigger_id: UUID, request: Request,
        signature: Annotated[str, Header(
            alias="X-Senly-Signature", json_schema_extra={"pattern": "^[a-f0-9]{64}$"},
        )],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(service_token)],
    ) -> WebhookReceiptView:
        if credentials is None:
            raise IdentityFailure(401, "SERVICE_TOKEN_REQUIRED", "Webhook 请求需要服务令牌")
        identity = await run_in_threadpool(
            receiver.identity.authenticate_service_token, SecretStr(credentials.credentials),
        )
        body = await read_body(request, trigger_id)
        receipt = await run_in_threadpool(
            receiver.receive, trigger_id, identity, body, signature,
        )
        return WebhookReceiptView(
            event_id=receipt.event_id, run_id=receipt.run.run_id, replayed=receipt.replayed,
        )

    if receiver.provider_executor is not None:
        @router.post(
            "/triggers/{trigger_id}/github", status_code=202, response_model=WebhookReceiptView,
            responses={204: {"description": "GitHub 仓库 Webhook 登记校验已接收"}},
            operation_id="receiveGitHubPush", openapi_extra={"security": [], "requestBody": {
                "required": True, "content": {"application/json": {"schema": {"type": "object"}}},
            }},
        )
        async def receive_github(
            trigger_id: UUID, request: Request,
            signature: Annotated[str, Header(alias="X-Hub-Signature-256")],
            event_name: Annotated[str, Header(alias="X-GitHub-Event")],
        ) -> WebhookReceiptView | Response:
            body = await read_body(request, trigger_id)
            receipt = await run_in_threadpool(
                receiver.receive_github, trigger_id, body, signature, event_name,
            )
            if receipt is None:
                return Response(status_code=204)
            return WebhookReceiptView(
                event_id=receipt.event_id, run_id=receipt.run.run_id, replayed=receipt.replayed,
            )

        @router.post(
            "/triggers/{trigger_id}/feishu", response_model=FeishuAcknowledgement,
            response_model_exclude_none=True, operation_id="receiveFeishuMessage",
            openapi_extra={"security": [], "requestBody": {"required": True, "content": {
                "application/json": {"schema": FeishuEncryptedBody.model_json_schema()},
            }}},
        )
        async def receive_feishu(
            trigger_id: UUID, request: Request,
            signature: Annotated[str | None, Header(alias="X-Lark-Signature")] = None,
            timestamp: Annotated[str | None, Header(alias="X-Lark-Request-Timestamp")] = None,
            nonce: Annotated[str | None, Header(alias="X-Lark-Request-Nonce")] = None,
        ) -> FeishuAcknowledgement:
            body = await read_body(request, trigger_id)
            return await run_in_threadpool(
                receiver.receive_feishu, trigger_id, body, signature, timestamp, nonce,
            )

        @router.get(
            "/triggers/{trigger_id}/wecom", response_class=PlainTextResponse,
            operation_id="verifyWeComCallback", openapi_extra={"security": []},
        )
        def verify_wecom_url(
            trigger_id: UUID, query: Annotated[WeComChallengeQuery, Query()],
        ) -> PlainTextResponse:
            return PlainTextResponse(receiver.verify_wecom_url(trigger_id, query))

        @router.post(
            "/triggers/{trigger_id}/wecom", response_class=Response,
            operation_id="receiveWeComMessage", openapi_extra={"security": [], "requestBody": {
                "required": True, "content": {
                    media_type: {"schema": {"type": "string"}}
                    for media_type in ("application/xml", "text/xml")
                },
            }},
        )
        async def receive_wecom(
            trigger_id: UUID, request: Request, signature: Annotated[WeComSignature, Query()],
        ) -> Response:
            body = await read_body(request, trigger_id, ("application/xml", "text/xml"))
            await run_in_threadpool(receiver.receive_wecom, trigger_id, body, signature)
            return Response(status_code=200)

    return router
