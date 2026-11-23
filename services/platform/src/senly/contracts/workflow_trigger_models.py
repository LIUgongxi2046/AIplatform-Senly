from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .workflow_models import WorkflowLabel, WorkflowVariableName


class TriggerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: WorkflowLabel
    enabled: StrictBool


class ScheduleTriggerDraft(TriggerDraft):
    kind: Literal["SCHEDULE"]
    cron: Annotated[str, Field(min_length=1, max_length=128)]
    timezone: Annotated[str, Field(
        max_length=64, pattern=r"^[A-Za-z][A-Za-z0-9+_-]*(?:/[A-Za-z0-9+_-]+)*$",
    )]


class WebhookTriggerDraft(TriggerDraft):
    kind: Literal["WEBHOOK"]
    path: Annotated[str, Field(
        max_length=256, pattern=r"^/[-A-Za-z0-9_]+(?:/[-A-Za-z0-9_]+)*$",
    )]
    credential_variable: WorkflowVariableName


type WorkflowPlugin = Literal["企业微信", "飞书", "GitHub"]


class PluginTriggerDraft(TriggerDraft):
    kind: Literal["PLUGIN"]
    plugin: WorkflowPlugin
    event: WorkflowLabel
    credential_variable: WorkflowVariableName


type WorkflowTriggerDraft = Annotated[
    ScheduleTriggerDraft | WebhookTriggerDraft | PluginTriggerDraft, Field(discriminator="kind"),
]
type WorkflowTriggerDrafts = Annotated[list[WorkflowTriggerDraft], Field(max_length=100)]


class LegacyTriggerFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: WorkflowLabel = Field(alias="触发器名称")
    kind: Literal["定时触发", "Webhook 触发", "插件事件"] = Field(alias="触发类型")
    cron: str = Field(alias="Cron")
    timezone: str = Field(alias="时区")
    path: str = Field(alias="Webhook路径")
    plugin: Literal["企业微信", "飞书", "GitHub"] = Field(alias="插件")
    event: str = Field(alias="事件")
    credential: str = Field(alias="认证")
    state: Literal["启用", "停用"] = Field(alias="状态")


class LegacyTriggerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: WorkflowLabel
    name: WorkflowLabel
    kind: Literal["定时触发", "Webhook 触发", "插件事件"] = Field(alias="type")
    cron: str
    timezone: str = Field(alias="timeZone")
    path: str = Field(alias="webhookPath")
    credential: str = Field(alias="credential_ref")
    enabled: StrictBool
    fields: LegacyTriggerFields

    def consistent(self) -> bool:
        fields = self.fields
        return (
            self.name, self.kind, self.cron, self.timezone, self.path,
            self.credential, self.enabled,
        ) == (
            fields.name, fields.kind, fields.cron, fields.timezone, fields.path,
            fields.credential, fields.state == "启用",
        )

    def normalized(self, credentials: dict[str, str]) -> WorkflowTriggerDraft | None:
        if self.kind == "定时触发":
            return ScheduleTriggerDraft(
                name=self.name, enabled=self.enabled, kind="SCHEDULE",
                cron=self.cron, timezone=self.timezone,
            )
        credential = credentials.get(self.credential)
        if credential is None:
            return None
        if self.kind == "Webhook 触发":
            return WebhookTriggerDraft(
                name=self.name, enabled=self.enabled, kind="WEBHOOK",
                path=self.path, credential_variable=credential,
            )
        return PluginTriggerDraft(
            name=self.name, enabled=self.enabled, kind="PLUGIN",
            plugin=self.fields.plugin, event=self.fields.event, credential_variable=credential,
        )
