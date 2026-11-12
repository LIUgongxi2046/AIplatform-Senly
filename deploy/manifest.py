import argparse
from pathlib import Path
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EnvironmentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_class: Literal["DEVELOPMENT", "VERIFICATION", "PRODUCTION"]
    data_mode: Literal["SIMULATED", "REAL"]
    environment_id: UUID | None
    service_identity_ref: UUID | None
    database_ref: UUID | None
    retrieval_database_ref: UUID | None
    object_namespace_ref: UUID | None
    secret_provider_ref: UUID | None
    secret_namespace_ref: UUID | None
    model_budget_ref: UUID | None
    device_registry_ref: UUID | None
    network_policy_ref: UUID | None
    current_authorization_ref: UUID | None
    retention_policy_ref: UUID | None
    dependency_verification_ref: UUID | None

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        if self.environment_class == "PRODUCTION" and self.data_mode != "REAL":
            raise ValueError("生产环境需要真实服务与数据身份")
        return self

    def require_ready(self) -> None:
        missing = [name for name in type(self).model_fields if getattr(self, name) is None]
        if missing:
            raise ValueError("当前环境缺少必要引用 " + ", ".join(missing))


class DeploymentUnit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Literal["api", "worker", "connector", "web", "desktop", "browser-extension"]
    artifact_sha256: str | None = Field(pattern="^[a-f0-9]{64}$")
    artifact_signature_ref: UUID | None
    target_ref: UUID | None
    configuration_version_ref: UUID | None
    compatibility_evidence_ref: UUID | None
    previous_compatible_artifact_ref: UUID | None
    cpu_limit: str | None = Field(min_length=1)
    memory_limit: str | None = Field(min_length=1)
    replicas: int | None = Field(ge=1)
    readiness_probe_ref: UUID | None
    shutdown_policy_ref: UUID | None
    observed_status: Literal["NOT_RUN", "VERIFIED"]

    def require_ready(self) -> None:
        fields: tuple[str, ...] = (
            "artifact_sha256",
            "artifact_signature_ref",
            "target_ref",
            "configuration_version_ref",
            "compatibility_evidence_ref",
        )
        if self.name in {"api", "worker", "connector"}:
            fields += (
                "cpu_limit",
                "memory_limit",
                "replicas",
                "readiness_probe_ref",
                "shutdown_policy_ref",
            )
        missing = [name for name in fields if getattr(self, name) is None]
        if missing or self.observed_status != "VERIFIED":
            raise ValueError("部署单元缺少实际验证 " + self.name + " " + ", ".join(missing))


class DeploymentManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"]
    release_id: UUID | None
    source_digest: str | None = Field(pattern="^[a-f0-9]{64}$")
    sbom_ref: UUID | None
    engineering_evidence_ref: UUID | None
    release_decision_ref: UUID | None
    environments: tuple[EnvironmentDefinition, ...] = Field(min_length=3, max_length=3)
    units: tuple[DeploymentUnit, ...] = Field(min_length=6, max_length=6)
    production_verification: Literal["NOT_RUN", "VERIFIED"]

    @model_validator(mode="after")
    def validate_isolation(self) -> Self:
        classes = {item.environment_class for item in self.environments}
        if classes != {"DEVELOPMENT", "VERIFICATION", "PRODUCTION"}:
            raise ValueError("部署清单需要开发、验证及生产三类独立环境")
        units = {item.name for item in self.units}
        if units != {"api", "worker", "connector", "web", "desktop", "browser-extension"}:
            raise ValueError("部署清单缺少固定构建单元或存在重复")
        for field in (
            "environment_id",
            "service_identity_ref",
            "database_ref",
            "retrieval_database_ref",
            "object_namespace_ref",
            "secret_namespace_ref",
            "model_budget_ref",
            "device_registry_ref",
        ):
            values = [
                getattr(item, field)
                for item in self.environments
                if getattr(item, field) is not None
            ]
            if len(values) != len(set(values)):
                raise ValueError("环境引用需要独立 " + field)
        return self

    def require_ready(self, environment_class: str) -> None:
        required = (
            self.release_id,
            self.source_digest,
            self.sbom_ref,
            self.engineering_evidence_ref,
            self.release_decision_ref,
        )
        if any(value is None for value in required):
            raise ValueError("部署缺少当前制品、SBOM、工程证据或有效发布决定")
        selected = next(
            item for item in self.environments if item.environment_class == environment_class
        )
        selected.require_ready()
        for unit in self.units:
            unit.require_ready()
        if environment_class == "PRODUCTION" and self.production_verification != "VERIFIED":
            raise ValueError("生产独立验收尚未完成")


def main() -> None:
    parser = argparse.ArgumentParser(description="验证部署模板结构及必要运行引用")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--require-ready", choices=("DEVELOPMENT", "VERIFICATION", "PRODUCTION"))
    arguments = parser.parse_args()
    manifest = DeploymentManifest.model_validate_json(arguments.manifest.read_text())
    if arguments.require_ready is not None:
        manifest.require_ready(arguments.require_ready)
    print("部署清单检查通过")


if __name__ == "__main__":
    main()
