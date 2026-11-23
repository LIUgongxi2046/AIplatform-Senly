from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.assets.model_verification import verify_model_input_sources
from senly.assets.revisions import AssetService
from senly.contracts.capability_models import (
    ModelVerificationInput,
    ModelVerificationInputDefinition,
    ModelVerificationProfileDefinition,
    ModelView,
)
from senly.identity.models import TrustedExecutionContext

type AssetAuthority = Callable[[Connection, UUID], TrustedExecutionContext]


@dataclass(frozen=True)
class VerificationAssets:
    profile: ModelVerificationProfileDefinition
    input: ModelVerificationInputDefinition
    profile_version: str
    input_version: str
    profile_checksum: str
    input_checksum: str


def read_verification_assets(
    connection: Connection,
    assets: AssetService,
    authorize_asset: AssetAuthority,
    context: TrustedExecutionContext,
    model: ModelView,
    request: ModelVerificationInput,
) -> VerificationAssets:
    if not connection.in_transaction():
        raise ValueError("模型验证资料读取需要当前事务")
    if (context.environment_id, context.organization_id, context.resource_id, context.action) != (
        model.environment_id,
        model.organization_id,
        model.model_id,
        "model.verify",
    ):
        raise PermissionError("模型验证身份或范围不一致")

    def asset_authority(
        current: Connection,
        original: TrustedExecutionContext,
        revision_id: UUID,
        action: str,
    ) -> TrustedExecutionContext:
        if current is not connection or action != "asset_revision.read":
            raise PermissionError("资产读取需要当前事务及独立读取授权")
        if (
            original.environment_id != context.environment_id
            or original.organization_id != context.organization_id
            or original.executor_id != context.executor_id
            or original.initiator_id != context.initiator_id
            or original.purpose != context.purpose
        ):
            raise PermissionError("资产依赖主体或范围与模型验证不一致")
        authority = authorize_asset(current, revision_id)
        if (
            authority.environment_id != context.environment_id
            or authority.organization_id != context.organization_id
            or authority.executor_id != context.executor_id
            or authority.initiator_id != context.initiator_id
            or authority.purpose != context.purpose
            or authority.resource_id != revision_id
            or authority.action != action
        ):
            raise PermissionError("资产读取授权与模型验证主体或范围不一致")
        return authority

    reader = AssetService(
        assets.engine, assets.schemas, asset_authority, kind_schemas=assets.kind_schemas
    )

    def read(revision_id: UUID, kind: str):
        authority = asset_authority(connection, context, revision_id, "asset_revision.read")
        return reader.read_published_in_transaction(connection, authority, revision_id, kind)

    profile_record = read(request.profile_ref, "MODEL_VERIFICATION_PROFILE")
    input_record = read(request.input_ref, "MODEL_VERIFICATION_INPUT")
    profile = ModelVerificationProfileDefinition.model_validate(profile_record.content.content)
    input_definition = ModelVerificationInputDefinition.model_validate(input_record.content.content)
    if (
        profile.model_id != model.model_id
        or profile.model_revision != model.revision
        or request.revision != model.revision
        or profile.configuration != model.definition
        or profile.input_ref != request.input_ref
        or profile.input_checksum != input_record.content.checksum
        or profile.scope_ref != request.scope_ref
        or profile.budget_scope_id != request.budget_scope_id
        or profile.purpose != context.purpose
        or input_definition.purpose != context.purpose
        or input_definition.data_policy_ref != model.definition.data_policy_ref
        or input_definition.retention_policy_id != model.definition.retention_policy_id
        or not profile.valid_from <= datetime.now(UTC) < profile.expires_at
    ):
        raise ValueError("模型验证资料与当前配置、范围或有效期不一致")
    verify_model_input_sources(connection, context, input_record.content)
    return VerificationAssets(
        profile=profile,
        input=input_definition,
        profile_version=profile_record.revision.revision,
        input_version=input_record.revision.revision,
        profile_checksum=profile_record.content.checksum,
        input_checksum=input_record.content.checksum,
    )
