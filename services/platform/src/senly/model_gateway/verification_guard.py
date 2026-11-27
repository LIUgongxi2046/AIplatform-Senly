import json
from collections.abc import Callable
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.agent.verification import VERIFICATION_CHECKS
from senly.assets.revisions import AssetService
from senly.context.service import Context
from senly.contracts.capability_models import ModelVerificationInput
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.metering.models import PriceDefinition
from senly.model_gateway.bindings import BoundModel, ModelBindings
from senly.model_gateway.cp01 import GatewayRequest
from senly.model_gateway.errors import ModelInputError
from senly.model_gateway.provider import ProviderEndpoint
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.tokenizer import PreparedTokenizer
from senly.model_gateway.verification_assets import read_verification_assets
from senly.model_gateway.verification_execution import record_verification_execution
from senly.runtime.queue import JobLease


class VerificationGuard:
    def __init__(
        self,
        registry: ModelRegistry,
        bindings: ModelBindings,
        assets: AssetService,
        policies: Context,
        asset_authority: Callable[
            [Connection, TrustedExecutionContext, UUID], TrustedExecutionContext
        ],
        policy_authority: Callable[[Connection, TrustedExecutionContext], TrustedExecutionContext],
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
        endpoint_for: Callable[[BoundModel], ProviderEndpoint],
        tokenizer_for: Callable[[BoundModel], PreparedTokenizer],
        authority_guard: Callable[
            [Connection, TrustedExecutionContext, JobLease, ModelVerificationInput, UUID], None
        ],
    ) -> None:
        self.registry = registry
        self.bindings = bindings
        self.assets = assets
        self.policies = policies
        self.asset_authority = asset_authority
        self.policy_authority = policy_authority
        self.authorize = authorize
        self.endpoint_for = endpoint_for
        self.tokenizer_for = tokenizer_for
        self.authority_guard = authority_guard

    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        bound: BoundModel,
    ) -> None:
        self._check(connection, context, lease, request, verification, bound, True, None)

    def prepare(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        verification_id: UUID,
    ) -> UUID:
        self.authorize(connection, context, request.selection.model_id, "model.verify")
        bound = self.bindings.verification_candidate(connection, lease, request.selection)
        return self._check(
            connection, context, lease, request, verification, bound, False, verification_id
        )

    def _check(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        bound: BoundModel,
        require_existing: bool,
        verification_id: UUID | None,
    ) -> UUID:
        if verification_id is None:
            verification_id = cast(
                UUID,
                connection.execute(
                    text(
                        "SELECT verification_id FROM model_gateway.verification_execution "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND run_id=:run AND step_id=:step AND job_id=:job"
                    ),
                    {
                        "environment": lease.environment_id,
                        "organization": lease.organization_id,
                        "run": lease.run_id,
                        "step": lease.step_id,
                        "job": lease.job_id,
                    },
                ).scalar_one(),
            )
        self.authority_guard(connection, context, lease, verification, verification_id)
        if request.invocation_key != f"model-verification:{verification_id}":
            raise ModelInputError("模型验证调用标识与原运行依据不一致")
        model = self.registry.current(
            connection, context.environment_id, context.organization_id, request.selection.model_id
        )
        assets = read_verification_assets(
            connection,
            self.assets,
            lambda current, revision: self.asset_authority(current, context, revision),
            context,
            model,
            verification,
        )
        authority = self.policy_authority(connection, context)
        if (
            authority.environment_id != context.environment_id
            or authority.organization_id != context.organization_id
            or authority.initiator_id != context.initiator_id
            or authority.executor_id != context.executor_id
            or authority.purpose != context.purpose
        ):
            raise PermissionError("政策读取授权与模型验证主体不一致")
        policy = self.policies.read_current_policy_in_transaction(
            connection,
            authority,
            assets.input.data_policy_ref,
            bound.definition.provider,
            bound.definition.region,
            self.authorize,
        )
        profile = assets.profile
        if any(check.check_id not in VERIFICATION_CHECKS for check in profile.required_checks):
            raise ModelInputError("模型验证配置包含尚未实现的检查项目")
        endpoint = self.endpoint_for(bound)
        tokenizer = self.tokenizer_for(bound)
        price_document = connection.execute(
            text(
                "SELECT definition FROM metering.pricing WHERE environment_id=:environment "
                "AND organization_id=:organization AND pricing_version=:pricing"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "pricing": bound.definition.pricing_version,
            },
        ).scalar_one()
        price = PriceDefinition.model_validate(price_document)
        if (
            parameter_digest({"input": request.input})
            != parameter_digest({"input": assets.input.input})
            or parameter_digest({"input": json.loads(request.serialized_input)})
            != parameter_digest({"input": request.input})
            or request.purpose != profile.purpose
            or request.budget_scope_id != profile.budget_scope_id
            or request.max_output_tokens != profile.max_output_tokens
            or request.capacity.model_dump() != profile.capacity.model_dump()
            or request.currency != profile.pricing.currency
            or request.reservation_amount != Decimal(profile.reservation_amount)
            or endpoint.model_dump(mode="json", exclude={"protocol"}) != profile.endpoint.model_dump(
                mode="json"
            )
            or tokenizer.definition.model_dump(mode="json")
            != profile.tokenizer.model_dump(mode="json")
            or price.model_dump(mode="json") != profile.pricing.model_dump(mode="json")
        ):
            raise ModelInputError("模型验证调用与已发布配置或输入不一致")
        return record_verification_execution(
            connection,
            self.bindings.queue,
            context,
            lease,
            request.selection,
            verification,
            assets,
            policy.version,
            parameter_digest(verification.model_dump(mode="json")),
            verification_id=verification_id,
            require_existing=require_existing,
        )
