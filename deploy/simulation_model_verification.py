from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from pydantic import SecretStr
from senly.assets.revisions import AssetService
from senly.content.simulation import SimulatedSourceAuthority
from senly.context.service import Context
from senly.contracts.capability_models import ModelView
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.metering.models import BudgetDefinition, PriceDefinition, PriceRate
from senly.metering.store import MeteringStore
from senly.model_gateway.access import ModelAccessService
from senly.model_gateway.bindings import BoundModel, ModelBindings
from senly.model_gateway.cp01 import ModelGateway
from senly.model_gateway.credential import CredentialRotationService
from senly.model_gateway.openai_provider import create_provider_transport
from senly.model_gateway.provider import ProviderEndpoint, ProviderTransport
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.tokenizer import PreparedTokenizer, TokenizerDefinition
from senly.model_gateway.verification_attribution import VerificationAttribution
from senly.model_gateway.verification_authority import (
    VerificationAuthorityGuard,
    VerificationAuthorityStore,
    VerificationAuthorization,
    VerificationSessionScopeGuard,
)
from senly.model_gateway.verification_guard import VerificationGuard
from senly.model_gateway.verification_manifest import simulated_verification_manifest
from senly.model_gateway.verification_service import VerificationService
from senly.model_gateway.verification_worker import VerificationScheduler, VerificationWorker
from senly.runtime.queue import RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy.engine import Connection

QUEUE = "simulation-model-verification"
NODE = "verify-model"
SUBJECT = "simulation-model-verification-service"


def verification_input(
    model: ModelView, purpose: str, source: SimulatedSourceAuthority, source_policy: UUID,
) -> dict[str, object]:
    return {
        "kind": "MODEL_VERIFICATION_INPUT",
        "name": "SIMULATED模型验证输入",
        "owner_id": str(model.owner_id),
        "purpose": purpose,
        "input": {"text": "验证当前模型服务的响应与原生用量记录。"},
        "input_schema": {
            "type": "object",
            "required": ["text"],
            "properties": {"text": {"type": "string"}},
            "additionalProperties": False,
        },
        "source_refs": [str(source.source_id)],
        "source_bindings": [{
            "source_policy_ref": str(source_policy),
            "source_policy_version": "1",
            "source_id": str(source.source_id),
            "source_version": source.source_version,
            "acl_version": str(source.acl_version),
            "license_ref": str(source.license_ref),
            "retention_policy_id": str(source.retention_policy_id),
        }],
        "data_policy_ref": str(model.definition.data_policy_ref),
        "retention_policy_id": str(model.definition.retention_policy_id),
    }


def verification_pricing(model: ModelView, context: TrustedExecutionContext) -> PriceDefinition:
    return PriceDefinition(
        pricing_version=model.definition.pricing_version,
        currency="CNY",
        source_ref=context.approval_ref,
        source_version="SIMULATED-request-pricing-v1",
        usage_mapping_ref=model.definition.usage_mapping_ref,
        rates=(PriceRate(source_field="request_count", native_unit="request",
                         unit_amount=Decimal("0.01"), unit_quantity=Decimal(1)),),
        rounding="ROUND_HALF_EVEN",
    )


def register_verification_budget(
    connection: Connection, model: ModelView, context: TrustedExecutionContext,
    budget_scope_id: UUID, expires_at: datetime,
) -> PriceDefinition:
    price = verification_pricing(model, context)
    meter = MeteringStore()
    scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
    meter.create_budget(
        connection, scope,
        BudgetDefinition(
            scope_id=budget_scope_id, parent_scope_id=None, currency=price.currency,
            limit_amount=Decimal("1.00"), confirmed_amount=Decimal(0), reserved_amount=Decimal(0),
            valid_from=datetime.now(UTC) - timedelta(minutes=1), valid_until=expires_at,
            approval_ref=uuid4(),
        ),
        context.executor_id, "SIMULATED模型验证独立预算",
    )
    meter.register_price(connection, scope, price)
    return price


class SimulationModelVerification:
    def __init__(
        self,
        registry: ModelRegistry,
        results: ResultStore,
        assets: AssetService,
        policies: Context,
        access: ModelAccessService,
        credentials: CredentialRotationService,
        identity: IdentityService,
        authentication: ContextVar[AuthenticatedIdentity | None],
        worker_identity: Callable[[VerificationAuthorization], tuple[AuthenticatedIdentity, UUID]],
        asset_authority: Callable[
            [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
        ],
        *,
        endpoint: ProviderEndpoint,
        tokenizer_cache: Path,
        credential_ref: UUID,
        provider_credential: SecretStr,
        valid_from: datetime,
        valid_until: datetime,
        extra_endpoints: Mapping[UUID, ProviderEndpoint] | None = None,
        extra_secrets: Sequence[SecretVersion] = (),
        extra_tokenizers: Mapping[UUID, TokenizerDefinition] | None = None,
    ) -> None:
        if not isinstance(identity.store, PostgresIdentityStore):
            raise TypeError("模型验证需要持久身份存储")
        store = identity.store
        engine = registry.engine
        organization_id = endpoint.organization_id
        self.application_id = uuid5(organization_id, QUEUE)
        self.endpoint = endpoint
        manifest_id = uuid5(self.application_id, "manifest-v1")
        self.tokenizer = TokenizerDefinition(
            tokenizer_ref=uuid5(self.application_id, "cl100k-base"),
            encoding_name="cl100k_base",
            library_version="0.14.0",
            source_ref=uuid5(self.application_id, "tokenizer-encoding-source"),
            source_version="SIMULATED-cl100k_base-1",
        )
        manifest = simulated_verification_manifest(
            self.application_id, manifest_id, results, QUEUE, NODE,
        )
        runs = RunService(StreamStore(engine, results, timedelta(hours=1)), manifest,
                          mode="SIMULATED")
        authorities = VerificationAuthorityStore()
        bindings = ModelBindings(registry, RuntimeQueue(engine))
        consumer_id = uuid5(self.application_id, "provider-credential-consumer")
        secret_versions: list[SecretVersion] = [
            SecretVersion(
                credential_ref=credential_ref,
                version_id=uuid5(credential_ref, "simulated-current-v1"),
                environment_id=endpoint.environment_id,
                consumer_ids=frozenset({consumer_id}),
                purpose=endpoint.credential_purpose,
                valid_from=valid_from,
                valid_until=valid_until,
                revoked_at=None,
                value=provider_credential,
            ),
        ]
        for extra_secret in extra_secrets:
            secret_versions.append(
                SecretVersion(
                    credential_ref=extra_secret.credential_ref,
                    version_id=extra_secret.version_id,
                    environment_id=extra_secret.environment_id,
                    consumer_ids=extra_secret.consumer_ids | frozenset({consumer_id}),
                    purpose=extra_secret.purpose,
                    valid_from=extra_secret.valid_from,
                    valid_until=extra_secret.valid_until,
                    revoked_at=extra_secret.revoked_at,
                    value=extra_secret.value,
                )
            )
        secrets = SimulatedSecretProvider(consumer_id, tuple(secret_versions))

        def authorize(
            connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
        ) -> None:
            current = authentication.get()
            if current is None:
                raise PermissionError("模型验证缺少当前认证依据")
            require_current_authorization(
                connection, store, identity, context, resource, action,
                restricted_locks=True, authenticated_identity=current,
            )

        registered_endpoints = {endpoint.endpoint_ref: endpoint, **(extra_endpoints or {})}

        def endpoint_for(bound: BoundModel) -> ProviderEndpoint:
            matched = registered_endpoints.get(bound.definition.endpoint_ref)
            if matched is None:
                raise PermissionError("模型没有当前 SIMULATED 端点登记")
            return matched

        registered_tokenizers = dict(extra_tokenizers or {})

        @cache
        def prepared_tokenizer(endpoint_ref: UUID | None) -> PreparedTokenizer:
            chosen = (
                registered_tokenizers[endpoint_ref]
                if endpoint_ref is not None and endpoint_ref in registered_tokenizers
                else self.tokenizer
            )
            return PreparedTokenizer(chosen, tokenizer_cache)

        def tokenizer_for(bound: BoundModel) -> PreparedTokenizer:
            return prepared_tokenizer(bound.definition.endpoint_ref)

        def policy_authority(
            connection: Connection, context: TrustedExecutionContext
        ) -> TrustedExecutionContext:
            return asset_authority(connection, context, organization_id, "context.policy.read")

        def policy_guard(
            connection: Connection, context: TrustedExecutionContext, model: BoundModel
        ) -> None:
            extra = (extra_endpoints or {}).get(model.definition.endpoint_ref)
            if extra is not None:
                if (model.definition.provider, model.definition.region) != (
                    extra.provider, extra.region,
                ):
                    raise PermissionError("真实模型处理区域或供应商与登记端点不一致")
                return
            policies.read_current_policy_in_transaction(
                connection, policy_authority(connection, context), model.definition.data_policy_ref,
                model.definition.provider, model.definition.region, authorize,
            )

        guard = VerificationGuard(
            registry, bindings, assets, policies,
            lambda connection, context, revision: asset_authority(
                connection, context, revision, "asset_revision.read",
            ),
            policy_authority, authorize, endpoint_for, tokenizer_for,
            VerificationAuthorityGuard(authorities, store, identity, authorize),
        )
        gateway = ModelGateway(
            engine, registry, bindings, access=access, credentials=credentials,
            authorize=authorize, endpoint_for=endpoint_for, tokenizer_for=tokenizer_for,
            secrets=secrets, policy_guard=policy_guard, transport_for=create_provider_transport,
            verification_guard=guard,
        )
        self.gateway = gateway

        def service_context(
            _connection: Connection, proof: VerificationAuthorization
        ) -> TrustedExecutionContext:
            authenticated, delegation_id = worker_identity(proof)
            authentication.set(authenticated)
            return identity.authorize(authenticated, AccessRequest(
                environment_id=proof.environment_id, organization_id=proof.organization_id,
                resource_id=proof.model_id, action="model.verify", purpose=proof.purpose,
                delegation_id=delegation_id,
            ))

        self.start = VerificationService(
            registry, runs, guard, authorities, VerificationSessionScopeGuard(store, identity),
            application_id=self.application_id, manifest_id=manifest_id,
            queue=QUEUE, node_key=NODE, lifetime_seconds=300,
        )
        self.scheduler = VerificationScheduler(
            VerificationWorker(gateway, guard, results, runs), runs, authorities, service_context,
            VerificationAttribution(authorities),
            queue=QUEUE, manifest_id=manifest_id, node_key=NODE, lease_seconds=30,
        )

    def profile(
        self, model: ModelView, purpose: str, input_ref: UUID, input_checksum: str,
        budget_scope_id: UUID, price: PriceDefinition, valid_until: datetime,
    ) -> dict[str, object]:
        return {
            "kind": "MODEL_VERIFICATION_PROFILE",
            "name": "SIMULATED模型验证配置",
            "owner_id": str(model.owner_id),
            "model_id": str(model.model_id),
            "model_revision": model.revision,
            "configuration": model.definition.model_dump(mode="json"),
            "capability": "LLM",
            "input_ref": str(input_ref),
            "input_checksum": input_checksum,
            "purpose": purpose,
            "scope_ref": str(model.organization_id),
            "budget_scope_id": str(budget_scope_id),
            "endpoint": self.endpoint.model_dump(mode="json", exclude={"protocol"}),
            "tokenizer": self.tokenizer.model_dump(mode="json"),
            "capacity": {"input_tokens": 512, "output_tokens": 512, "context_tokens": 1024},
            "pricing": price.model_dump(mode="json"),
            "max_output_tokens": 32,
            "reservation_amount": "0.01",
            "required_checks": [{"check_id": check, "required": True} for check in (
                "endpoint", "identity", "capability", "usage",
            )],
            "valid_from": datetime.now(UTC).isoformat(),
            "expires_at": valid_until.isoformat(),
            "evidence_refs": [str(price.source_ref)],
        }
