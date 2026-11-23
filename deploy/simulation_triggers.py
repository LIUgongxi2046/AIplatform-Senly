from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from senly.contracts.workflow_models import WorkflowLabel
from senly.contracts.workflow_trigger_models import WorkflowPlugin
from senly.identity.secrets import SecretVersion
from senly.runtime.cron import (
    CatalogCronPublication,
    CronConfiguration,
    PublishedCron,
    catalog_schedule_id,
)
from senly.runtime.feishu_message import FEISHU_MESSAGE_EVENT, FeishuMessageSource
from senly.runtime.github_push import GitHubPushSource
from senly.runtime.trigger_events import TriggerPublication
from senly.runtime.webhooks import (
    CatalogPluginPublication,
    CatalogWebhookPublication,
    PublishedWebhook,
    catalog_plugin_id,
    catalog_webhook_id,
)
from senly.runtime.wecom_message import (
    WECOM_APPROVAL_EVENT,
    WECOM_MESSAGE_EVENT,
    WeComApprovalSource,
    WeComMessageSource,
)


class TriggerBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    application_id: UUID
    manifest_id: UUID
    name: WorkflowLabel
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    source_system_id: UUID
    executor_id: UUID
    event_schema_ref: Annotated[str, Field(min_length=1, max_length=256)]

    def publication(self, trigger_id: UUID, node_kind: str) -> TriggerPublication:
        return TriggerPublication(
            trigger_id=trigger_id, revision=self.revision, node_key=f"{node_kind}:{trigger_id}",
            source_system_id=self.source_system_id, executor_id=self.executor_id,
            event_schema_ref=self.event_schema_ref,
        )


class CronBinding(TriggerBinding):
    configuration: CronConfiguration

    def bind(self, environment_id: UUID, organization_id: UUID) -> tuple[UUID, PublishedCron]:
        trigger_id = catalog_schedule_id(self.application_id, self.name)
        admission = CatalogCronPublication(
            self.application_id, self.manifest_id, self.name,
            self.publication(trigger_id, "trigger-schedule"),
        )
        return trigger_id, PublishedCron(
            environment_id, organization_id, self.purpose, admission, self.configuration,
        )


class SignedBinding(TriggerBinding):
    credential_ref: UUID
    max_body_bytes: Annotated[int, Field(gt=0)]
    signature_window_seconds: Annotated[int, Field(gt=0)]
    run_timeout_seconds: Annotated[int, Field(gt=0)]
    delegation_id: UUID | None = None

    def bind(
        self, environment_id: UUID, organization_id: UUID,
        admission: CatalogWebhookPublication | CatalogPluginPublication,
        *, github_push: GitHubPushSource | None = None,
        feishu_message: FeishuMessageSource | None = None,
        wecom_message: WeComMessageSource | None = None,
        wecom_approval: WeComApprovalSource | None = None,
    ) -> PublishedWebhook:
        return PublishedWebhook(
            environment_id, organization_id, self.purpose, admission, self.credential_ref,
            self.max_body_bytes, timedelta(seconds=self.signature_window_seconds),
            timedelta(seconds=self.run_timeout_seconds), self.delegation_id,
            github_push=github_push, feishu_message=feishu_message,
            wecom_message=wecom_message, wecom_approval=wecom_approval,
        )


class WebhookBinding(SignedBinding):
    kind: Literal["WEBHOOK"]
    path: str

    def admission(self) -> CatalogWebhookPublication:
        trigger_id = catalog_webhook_id(self.application_id, self.name)
        return CatalogWebhookPublication(
            self.application_id, self.manifest_id, self.name, self.path,
            self.publication(trigger_id, "trigger-webhook"),
        )


class PluginBinding(SignedBinding):
    kind: Literal["PLUGIN"]
    plugin: WorkflowPlugin
    event: WorkflowLabel
    github_push: GitHubPushSource | None = None
    feishu_message: FeishuMessageSource | None = None
    wecom_message: WeComMessageSource | None = None
    wecom_approval: WeComApprovalSource | None = None

    @model_validator(mode="after")
    def validate_provider(self) -> "PluginBinding":
        if self.github_push is not None and (
            (self.plugin, self.event) != ("GitHub", "push")
            or self.github_push.credential_ref == self.credential_ref
        ):
            raise ValueError("GitHub push 需要对应的插件声明及独立验签凭证")
        source = self.feishu_message
        if source is not None and (
            (self.plugin, self.event) != ("飞书", FEISHU_MESSAGE_EVENT)
            or len({
                self.credential_ref, source.encrypt_key_ref, source.verification_token_ref,
            }) != 3
        ):
            raise ValueError("飞书接收消息需要对应的插件声明及独立凭证")
        for event, wecom in ((WECOM_MESSAGE_EVENT, self.wecom_message),
                             (WECOM_APPROVAL_EVENT, self.wecom_approval)):
            if wecom is not None and (
                (self.plugin, self.event) != ("企业微信", event)
                or len({self.credential_ref, wecom.encrypt_key_ref, wecom.token_ref}) != 3
            ):
                raise ValueError("企业微信回调需要对应的插件声明及独立凭证")
        return self

    def admission(self) -> CatalogPluginPublication:
        trigger_id = catalog_plugin_id(self.application_id, self.name)
        return CatalogPluginPublication(
            self.application_id, self.manifest_id, self.name, self.plugin, self.event,
            self.publication(trigger_id, "trigger-plugin"),
        )


class TriggerConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    version: Literal[1]
    environment_id: UUID
    organization_id: UUID
    cron: tuple[CronBinding, ...]
    signed_events: tuple[
        Annotated[WebhookBinding | PluginBinding, Field(discriminator="kind")], ...,
    ]


class TriggerCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    version: Literal[1]
    consumer_id: UUID
    credentials: Annotated[tuple[SecretVersion, ...], Field(min_length=1)]
