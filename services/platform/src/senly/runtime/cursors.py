from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from itsdangerous import URLSafeTimedSerializer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr

from senly.contracts.models import StreamEvent
from senly.identity.models import TrustedExecutionContext

from .errors import CursorUnavailable


class CursorBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["1.0.0"]
    principal_id: UUID
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    policy_version: Annotated[str, Field(min_length=1)]
    position: UUID


class PageBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["run_page"]
    principal_id: UUID
    environment_id: UUID
    organization_id: UUID
    policy_version: str
    filters_digest: str
    created_at: AwareDatetime
    run_id: UUID
    as_of: AwareDatetime
    scope_version: str | None = None


class CursorCodec:
    def __init__(self, secret: SecretStr, lifetime_seconds: int) -> None:
        if lifetime_seconds <= 0 or not secret.get_secret_value():
            raise ValueError("事件游标签发配置无效")
        self.serializer = URLSafeTimedSerializer(
            secret.get_secret_value(), salt="senly-run-cursor-1"
        )
        self.lifetime_seconds = lifetime_seconds

    def encode(self, context: TrustedExecutionContext, run_id: UUID, position: UUID) -> str:
        binding = CursorBinding(
            version="1.0.0",
            principal_id=context.executor_id,
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            run_id=run_id,
            policy_version=context.policy_version,
            position=position,
        )
        return self.serializer.dumps(binding.model_dump(mode="json"))

    def decode(self, value: str, context: TrustedExecutionContext, run_id: UUID) -> UUID:
        valid, payload = self.serializer.loads_unsafe(value, max_age=self.lifetime_seconds)
        if not valid:
            raise CursorUnavailable("事件游标签名无效或已过期")
        binding = CursorBinding.model_validate(payload)
        expected = CursorBinding(
            version="1.0.0",
            principal_id=context.executor_id,
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            run_id=run_id,
            policy_version=context.policy_version,
            position=binding.position,
        )
        if binding != expected:
            raise PermissionError("事件游标不属于当前主体、策略或Run")
        return binding.position

    def event(self, event: StreamEvent, context: TrustedExecutionContext) -> StreamEvent:
        signed_cursor = self.encode(context, event.run_id, UUID(event.cursor))
        data = event.data
        if data.kind == "snapshot":
            data = data.model_copy(
                update={"run": data.run.model_copy(update={"cursor": signed_cursor})}
            )
        return event.model_copy(update={"cursor": signed_cursor, "data": data})

    def page(
        self,
        context: TrustedExecutionContext,
        filters_digest: str,
        created_at: datetime,
        run_id: UUID,
        as_of: datetime,
        scope_version: str | None = None,
    ) -> str:
        body = PageBinding(
            kind="run_page",
            principal_id=context.executor_id,
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            policy_version=context.policy_version,
            filters_digest=filters_digest,
            created_at=created_at,
            run_id=run_id,
            as_of=as_of,
            scope_version=scope_version,
        )
        return self.serializer.dumps(body.model_dump(mode="json"))

    def decode_page(
        self,
        value: str,
        context: TrustedExecutionContext,
        filters_digest: str,
        scope_version: str | None = None,
    ) -> PageBinding:
        valid, payload = self.serializer.loads_unsafe(value, max_age=self.lifetime_seconds)
        if not valid:
            raise CursorUnavailable("列表游标签名无效或已经过期")
        body = PageBinding.model_validate(payload)
        if (
            body.principal_id,
            body.environment_id,
            body.organization_id,
            body.policy_version,
            body.filters_digest,
            body.scope_version,
        ) != (
            context.executor_id,
            context.environment_id,
            context.organization_id,
            context.policy_version,
            filters_digest,
            scope_version,
        ):
            raise PermissionError("列表游标与当前主体、策略或查询条件不一致")
        return body
