from typing import cast

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from referencing import Registry
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.content.sources import verify_source_authority
from senly.contracts.capability_models import (
    ModelVerificationInputDefinition,
    ModelVerificationProfileDefinition,
)
from senly.contracts.catalog_models import AssetContentView
from senly.identity.models import TrustedExecutionContext

from .errors import AssetFailure


def validate_model_verification_content(source: AssetContentView) -> None:
    if source.kind == "MODEL_VERIFICATION_INPUT":
        definition = ModelVerificationInputDefinition.model_validate(source.content)
        source_ids = {str(item.source_id) for item in definition.source_bindings}
        if (
            source_ids != {item.root for item in definition.source_refs}
            or len(source_ids) != len(definition.source_bindings)
            or any(
                item.retention_policy_id != definition.retention_policy_id
                for item in definition.source_bindings
            )
        ):
            raise AssetFailure(422, "MODEL_INPUT_SOURCES_INVALID", "验证输入来源或保留政策不一致")
        schema = definition.input_schema
        dialect = schema.get("$schema")
        if dialect is not None and dialect != Draft202012Validator.META_SCHEMA["$id"]:
            raise AssetFailure(
                422, "MODEL_INPUT_SCHEMA_DIALECT", "模型验证输入需要JSON Schema 2020-12"
            )
        meta_validator = cast(Validator, Draft202012Validator(Draft202012Validator.META_SCHEMA))
        if not meta_validator.is_valid(schema):
            raise AssetFailure(422, "MODEL_INPUT_SCHEMA_INVALID", "模型验证输入Schema无效")
        validator = cast(
            Validator,
            Draft202012Validator(
                schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER
            ),
        )
        if not validator.is_valid(definition.input):
            raise AssetFailure(422, "MODEL_INPUT_INVALID", "模型验证输入不符合登记Schema")
        return
    profile = ModelVerificationProfileDefinition.model_validate(source.content)
    configuration, endpoint = profile.configuration, profile.endpoint
    if (
        endpoint.environment_id != source.environment_id
        or endpoint.organization_id != source.organization_id
        or endpoint.endpoint_ref != configuration.endpoint_ref
        or endpoint.provider != configuration.provider
        or endpoint.region != configuration.region
        or endpoint.timeout_ms != configuration.timeout_ms
    ):
        raise AssetFailure(
            422, "MODEL_PROFILE_ENDPOINT_MISMATCH", "验证端点与模型配置或当前范围不一致"
        )
    address = endpoint.base_url
    if (
        address.username is not None
        or address.password is not None
        or address.query is not None
        or address.fragment is not None
        or (
            address.scheme != "https"
            and not (
                endpoint.mode.value == "SIMULATED"
                and address.scheme == "http"
                and address.host == "127.0.0.1"
            )
        )
    ):
        raise AssetFailure(422, "MODEL_PROFILE_ENDPOINT_INVALID", "验证端点地址或模式无效")
    if profile.valid_from >= profile.expires_at:
        raise AssetFailure(422, "MODEL_PROFILE_PERIOD_INVALID", "模型验证配置的有效区间无效")
    if (
        profile.max_output_tokens > profile.capacity.output_tokens
        or profile.max_output_tokens > profile.capacity.context_tokens
        or profile.capacity.input_tokens > profile.capacity.context_tokens
    ):
        raise AssetFailure(
            422, "MODEL_PROFILE_CAPACITY_INVALID", "验证输出预留或输入容量超过登记边界"
        )
    if not any(item.name == profile.capability for item in configuration.capabilities):
        raise AssetFailure(422, "MODEL_PROFILE_CAPABILITY_MISSING", "模型没有登记验证所需能力")
    checks = [item.check_id for item in profile.required_checks]
    if len(checks) != len(set(checks)) or not any(
        item.required for item in profile.required_checks
    ):
        raise AssetFailure(
            422, "MODEL_PROFILE_CHECKS_INVALID", "验证检查必须具有独立编号和必需检查"
        )
    pricing = profile.pricing
    if (
        pricing.pricing_version != configuration.pricing_version
        or pricing.usage_mapping_ref != configuration.usage_mapping_ref
        or len({item.source_field for item in pricing.rates}) != len(pricing.rates)
        or any(item.native_unit != configuration.native_unit for item in pricing.rates)
    ):
        raise AssetFailure(
            422, "MODEL_PROFILE_PRICING_INVALID", "验证计价版本、计量映射或原生单位不一致"
        )


def verify_model_input_sources(
    connection: Connection,
    context: TrustedExecutionContext,
    source: AssetContentView,
) -> None:
    if not connection.in_transaction():
        raise ValueError("模型输入来源核验需要调用方当前事务")
    if (
        source.kind != "MODEL_VERIFICATION_INPUT"
        or source.environment_id != context.environment_id
        or source.organization_id != context.organization_id
    ):
        raise AssetFailure(403, "MODEL_INPUT_SCOPE_DENIED", "验证输入正文与当前范围不一致")
    validate_model_verification_content(source)
    definition = ModelVerificationInputDefinition.model_validate(source.content)
    if definition.purpose != context.purpose:
        raise AssetFailure(403, "MODEL_INPUT_PURPOSE_DENIED", "验证输入用途与当前授权不一致")
    for binding in sorted(definition.source_bindings, key=lambda item: str(item.source_policy_ref)):
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "policy": binding.source_policy_ref,
            "version": int(binding.source_policy_version),
            "source": binding.source_id,
            "source_version": binding.source_version,
            "acl_version": int(binding.acl_version),
            "license": binding.license_ref,
            "retention": definition.retention_policy_id,
            "purpose": context.purpose,
            "source_ref": f"urn:senly:asset-content:{source.content_id}",
        }
        connection.execute(
            text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key,0))"),
            {
                "key": (
                    f"content-policy:{context.environment_id}:{context.organization_id}:"
                    f"{binding.source_policy_ref}"
                )
            },
        )
        policy = (
            connection.execute(
                text(
                    "SELECT p.* FROM content.source_policy p "
                    "JOIN content.source_revision s ON s.environment_id=p.environment_id "
                    "AND s.organization_id=p.organization_id AND s.source_id=p.source_id "
                    "AND s.source_version=p.source_version AND s.source_ref=:source_ref "
                    "WHERE p.environment_id=:environment AND p.organization_id=:organization "
                    "AND p.policy_id=:policy AND p.version=:version "
                    "AND p.source_id=:source AND p.source_version=:source_version "
                    "AND p.acl_version=:acl_version AND p.license_ref=:license "
                    "AND p.retention_policy_id=:retention AND p.purpose=:purpose "
                    "AND p.revoked_at IS NULL AND p.valid_from<=statement_timestamp() "
                    "AND p.valid_until>statement_timestamp() "
                    "AND NOT EXISTS(SELECT 1 FROM content.source_policy newer "
                    "WHERE newer.environment_id=p.environment_id "
                    "AND newer.organization_id=p.organization_id AND newer.policy_id=p.policy_id "
                    "AND newer.version>p.version) FOR SHARE OF p"
                ),
                values,
            )
            .mappings()
            .one_or_none()
        )
        if policy is None:
            raise AssetFailure(403, "MODEL_INPUT_SOURCE_DENIED", "验证输入来源政策或版本不可用")
        verify_source_authority(connection, context, policy)
