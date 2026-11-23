from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.personal_models import NotificationEventType, NotificationSettingsDefinition
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext


class AllowedEventPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed_event_types: set[NotificationEventType]


class EventPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool


class VerifiedNotificationPolicies(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: AllowedEventPolicy
    overdue: EventPolicy
    handoff: EventPolicy
    channel_exception: EventPolicy


class NotificationPolicyVerifier(Protocol):
    mode: str

    def verify(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        definition: NotificationSettingsDefinition,
    ) -> VerifiedNotificationPolicies: ...


class SimulatedNotificationPolicyVerifier:
    mode = "SIMULATED"

    def __init__(self, engine: Engine) -> None:
        self.table = Table(
            "notification_policy", MetaData(schema="personal"), autoload_with=engine
        )

    def verify(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        definition: NotificationSettingsDefinition,
    ) -> VerifiedNotificationPolicies:
        references: tuple[tuple[str, UUID], ...] = (
            ("ALLOWED_EVENT", definition.allowed_event_policy_ref),
            ("OVERDUE", definition.overdue_policy_ref),
            ("HANDOFF", definition.handoff_policy_ref),
            ("CHANNEL_EXCEPTION", definition.channel_exception_policy_ref),
        )
        now = datetime.now(UTC)
        allowed: AllowedEventPolicy | None = None
        event_policies: dict[str, EventPolicy] = {}
        for policy_id in sorted({reference for _, reference in references}):
            connection.execute(
                text(
                    "SELECT personal.lock_notification_policy_shared("
                    ":environment,:organization,:policy)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "policy": policy_id,
                },
            ).scalar_one()
        for kind, policy_id in references:
            row = connection.execute(
                select(self.table).where(
                    self.table.c.environment_id == context.environment_id,
                    self.table.c.organization_id == context.organization_id,
                    self.table.c.policy_id == policy_id,
                    self.table.c.environment_mode == self.mode,
                    self.table.c.kind == kind,
                    self.table.c.valid_from <= now,
                    self.table.c.valid_until > now,
                    self.table.c.revoked_at.is_(None),
                )
            ).mappings().one_or_none()
            if row is None:
                raise IdentityFailure(403, "NOTIFICATION_POLICY_DENIED", "当前范围缺少有效通知政策")
            if kind == "ALLOWED_EVENT":
                allowed = AllowedEventPolicy.model_validate(row["definition"])
            else:
                event_policies[kind] = EventPolicy.model_validate(row["definition"])
        if allowed is None:
            raise ValueError("通知事件政策缺失")
        if not set(definition.enabled_event_types).issubset(allowed.allowed_event_types):
            raise IdentityFailure(
                403, "NOTIFICATION_POLICY_DENIED", "提醒设置包含未经政策授权的事件"
            )
        return VerifiedNotificationPolicies(
            allowed=allowed,
            overdue=event_policies["OVERDUE"],
            handoff=event_policies["HANDOFF"],
            channel_exception=event_policies["CHANNEL_EXCEPTION"],
        )
