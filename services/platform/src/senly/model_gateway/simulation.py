from uuid import UUID

from pydantic import BaseModel, ConfigDict

from senly.contracts.capability_models import ModelCapability, ModelConfiguration, ModelCreateInput

SIMULATED_MODEL_DATA_VERSION = "SIMULATED-model-directory-v1"


class SimulatedModelReferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    endpoint_ref: UUID
    credential_ref: UUID
    auth_policy_ref: UUID
    capability_input_schema_ref: UUID
    capability_output_schema_ref: UUID
    capability_limits_ref: UUID
    input_limits_ref: UUID
    output_limits_ref: UUID
    usage_schema_ref: UUID
    usage_mapping_ref: UUID
    pricing_version: UUID
    data_policy_ref: UUID
    retention_policy_id: UUID
    service_objective_ref: UUID


def simulated_model_draft(owner_id: UUID, references: SimulatedModelReferences) -> ModelCreateInput:
    return ModelCreateInput(
        name="SIMULATED模型目录示例",
        owner_id=owner_id,
        definition=ModelConfiguration(
            provider="SIMULATED-model-directory",
            model_version=SIMULATED_MODEL_DATA_VERSION,
            endpoint_ref=references.endpoint_ref,
            region="SIMULATED-local",
            credential_ref=references.credential_ref,
            auth_policy_ref=references.auth_policy_ref,
            capabilities=[
                ModelCapability(
                    name="LLM",
                    input_schema_ref=references.capability_input_schema_ref,
                    output_schema_ref=references.capability_output_schema_ref,
                    limits_ref=references.capability_limits_ref,
                )
            ],
            input_limits_ref=references.input_limits_ref,
            output_limits_ref=references.output_limits_ref,
            usage_schema_ref=references.usage_schema_ref,
            usage_mapping_ref=references.usage_mapping_ref,
            pricing_version=references.pricing_version,
            native_unit="request",
            data_policy_ref=references.data_policy_ref,
            retention_policy_id=references.retention_policy_id,
            service_objective_ref=references.service_objective_ref,
            timeout_ms=5000,
        ),
    )
