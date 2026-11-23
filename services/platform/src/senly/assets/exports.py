import json
from collections.abc import Callable
from uuid import UUID

from senly.identity.models import TrustedExecutionContext

from .artifacts import ArtifactService
from .definitions import DefinitionService, package_file
from .errors import AssetFailure

type ObjectReader = Callable[[TrustedExecutionContext, UUID, str, str], tuple[bytes, str]]


def json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode()


def safe_name(value: str, fallback: str) -> str:
    cleaned = "".join(item for item in value if item.isalnum() or item in "-_")
    return cleaned or fallback


class AssetExportService:
    def __init__(
        self,
        definitions: DefinitionService,
        artifacts: ArtifactService,
        object_reader: ObjectReader | None,
    ) -> None:
        self.definitions = definitions
        self.artifacts = artifacts
        self.object_reader = object_reader

    def skill(
        self, context: TrustedExecutionContext, skill_id: UUID, format: str,
        revision: str | None = None,
    ) -> tuple[bytes, str, str]:
        paths = {
            "SKILL_MD": "SKILL.md",
            "TEMPLATE_MD": "templates/result.md",
            "RESULT_MD": "examples/output.json",
        }
        if format == "JSON_PACKAGE":
            package = self.definitions.skill_package(context, skill_id, revision=revision)
            filename = safe_name(package.name, "skill")
            return (
                json_bytes(package.model_dump(mode="json")),
                "application/json",
                filename + "-" + package.version + ".json",
            )
        path = paths.get(format)
        if path is None:
            raise AssetFailure(422, "ASSET_EXPORT_FORMAT_INVALID", "导出格式尚未登记")
        file = self.definitions.skill_file(context, skill_id, revision, path)
        if format == "SKILL_MD":
            if file is None:
                raise AssetFailure(409, "ASSET_FILE_UNAVAILABLE", "资产包缺少SKILL.md")
            return file.content.encode(), "text/markdown", "SKILL.md"
        if format == "TEMPLATE_MD":
            template = file.content if file is not None else "# 交付模板\n\n{{result}}\n"
            return template.encode(), "text/markdown", "templates-result.md"
        result = file.content if file is not None else "# 填充结果\n\n当前版本尚未登记填充结果。\n"
        return result.encode(), "text/markdown", "result.md"

    def context(
        self, context: TrustedExecutionContext, profile_id: UUID
    ) -> tuple[bytes, str, str]:
        view = self.definitions.get_context(context, profile_id, None)
        file = package_file(
            path="context-profile.json",
            resource_id=view.profile_id,
            resource_version=view.revision,
            media_type="application/json",
            content=json.dumps(view.definition.model_dump(mode="json"), ensure_ascii=False),
        )
        package = {
            "format_version": "1.0.0",
            "kind": "CONTEXT_PROFILE",
            "source_environment_id": str(view.environment_id),
            "source_organization_id": str(view.organization_id),
            "profile_id": str(view.profile_id),
            "version": view.revision,
            "owner": str(view.owner_id),
            "name": view.name,
            "definition": view.definition.model_dump(mode="json"),
            "evaluation_ref": None if view.evaluation_ref is None else str(view.evaluation_ref),
            "checksum": view.checksum,
            "files": [file.model_dump(mode="json")],
        }
        return (
            json_bytes(package),
            "application/json",
            safe_name(view.name, "context-profile") + "-" + view.revision + ".json",
        )

    def artifact(
        self, context: TrustedExecutionContext, artifact_id: UUID, version: str
    ) -> tuple[bytes, str, str]:
        if self.object_reader is None:
            raise AssetFailure(503, "OBJECT_STORAGE_UNAVAILABLE", "原件读取服务尚未接入")
        view = self.artifacts.get(context, artifact_id, version)
        content, filename = self.object_reader(
            context, view.object_ref, view.media_type, view.checksum
        )
        return content, view.media_type, filename
