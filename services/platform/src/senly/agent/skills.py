from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.agent.skill_bindings import SkillAssetVersion, SkillBinding, SkillPermission
from senly.assets import records
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService, require_authority, scope
from senly.assets.skill_files import authorize_external_skill_file, verify_skill_file_contents
from senly.contracts.asset_models import (
    AssetPackageFile,
    AssetPackageFileDescriptor,
    ContextProfileDefinition,
    Encoding,
    SkillDefinition,
)
from senly.contracts.catalog_models import AssetRevisionContentView
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext


def skill_files_checksum(files: Sequence[AssetPackageFileDescriptor | AssetPackageFile]) -> str:
    paths = [file.path for file in files]
    if len(paths) != len(set(paths)) or any(
        PurePosixPath(path).is_absolute()
        or ".." in PurePosixPath(path).parts
        or PurePosixPath(path).as_posix() != path
        or path == "."
        or "\\" in path
        for path in paths
    ):
        raise ValueError("Skill 包内文件路径重复或无效")
    return parameter_digest({
        "files": [
            file.model_dump(mode="json", exclude={"content"})
            for file in sorted(files, key=lambda file: file.path)
        ],
    })


@dataclass(frozen=True)
class ResolvedSkill:
    definition: SkillDefinition
    context_profile: ContextProfileDefinition
    instruction: AssetPackageFile
    files: tuple[AssetPackageFile, ...]


class SkillResolver:
    def __init__(
        self,
        assets: AssetService,
        current_roles: Callable[[Connection, TrustedExecutionContext], frozenset[str]],
    ) -> None:
        self.assets = assets
        self.current_roles = current_roles

    def bind_published(
        self, connection: Connection, context: TrustedExecutionContext,
        skill_id: UUID, dependency_versions: Mapping[UUID, str],
    ) -> SkillBinding:
        if skill_id not in dependency_versions:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_SKILL_VERSION_REQUIRED", "应用需要固定 Skill 修订",
            )
        scope(connection, context)
        current = self._authorize(connection, context, skill_id, "skill.read")
        skill = self.assets.read_published_dependency_in_transaction(
            connection, current, skill_id, dependency_versions[skill_id], "SKILL",
        )
        definition = SkillDefinition.model_validate(skill.content.content)
        profile_id = definition.context_profile_ref
        if profile_id not in dependency_versions:
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_SKILL_PROFILE_REQUIRED", "应用需要固定 Skill 上下文修订",
            )
        self._authorize(connection, current, profile_id, "context_profile.read")
        profile = self.assets.read_published_dependency_in_transaction(
            connection, current, profile_id, dependency_versions[profile_id], "CONTEXT_PROFILE",
        )
        self.assets.require_revision_dependency(
            connection, current, skill.revision, profile_id, profile.revision.revision,
        )
        targets = {"skill.read": skill_id, "context_profile.read": profile_id}
        if any(item.root not in targets for item in definition.required_permissions):
            raise AssetFailure(
                422, "DEBUG_WORKFLOW_SKILL_PERMISSION_REQUIRED", "Skill 需要已绑定的权限目标",
            )
        return SkillBinding(
            skill=self._version(skill), context_profile=self._version(profile),
            files_checksum=skill_files_checksum(records.read_published_skill_inventory(
                connection, current, skill.revision.asset_revision_id,
            )),
            permissions=tuple(
                SkillPermission(resource_id=targets[item.root], action=item.root)
                for item in definition.required_permissions
            ),
        )

    @staticmethod
    def _version(asset: AssetRevisionContentView) -> SkillAssetVersion:
        revision = asset.revision
        return SkillAssetVersion(
            asset_id=revision.asset_id, revision_id=revision.asset_revision_id,
            revision=revision.revision, checksum=asset.content.checksum,
        )

    def _authorize(
        self, connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = self.assets.authorize(connection, context, resource, action)
        require_authority(current, resource, action)
        if (
            current.environment_id, current.organization_id, current.initiator_id,
            current.executor_id, current.purpose,
        ) != (
            context.environment_id, context.organization_id, context.initiator_id,
            context.executor_id, context.purpose,
        ):
            raise PermissionError("Skill 授权与原任务主体或用途不一致")
        return current

    def _read_asset(
        self, connection: Connection, context: TrustedExecutionContext,
        version: SkillAssetVersion, kind: str,
    ) -> AssetRevisionContentView:
        current = self._authorize(connection, context, version.revision_id, "asset_revision.read")
        asset = self.assets.read_published_in_transaction(
            connection, current, version.revision_id, kind,
        )
        if (
            asset.revision.asset_id, asset.revision.revision, asset.content.checksum,
        ) != (version.asset_id, version.revision, version.checksum):
            raise PermissionError("资产当前版本与 Skill 发布清单不一致")
        return asset

    def _read(
        self, connection: Connection, context: TrustedExecutionContext,
        bindings: tuple[SkillBinding, ...], skill_id: UUID,
    ) -> tuple[
        SkillBinding, SkillDefinition, ContextProfileDefinition, list[AssetPackageFileDescriptor]
    ]:
        if not connection.in_transaction():
            raise ValueError("读取 Skill 需要调用方当前事务")
        matches = [item for item in bindings if item.skill.asset_id == skill_id]
        if len(matches) != 1:
            raise PermissionError("当前步骤发布清单没有唯一的指定 Skill")
        (binding,) = matches
        require_authority(context, skill_id, "skill.read")
        scope(connection, context)
        current = self._authorize(connection, context, skill_id, "skill.read")
        asset = self._read_asset(connection, current, binding.skill, "SKILL")
        definition = SkillDefinition.model_validate(asset.content.content)
        if (
            definition.purpose != context.purpose
            or definition.context_profile_ref != binding.context_profile.asset_id
        ):
            raise PermissionError("Skill 的用途或上下文引用与原发布不一致")
        required = {item.root for item in definition.required_permissions}
        if {item.action for item in binding.permissions} != required:
            raise PermissionError("Skill 发布清单未固定所需的权限目标")
        for permission in binding.permissions:
            self._authorize(connection, current, permission.resource_id, permission.action)
        profile = self._read_asset(connection, current, binding.context_profile, "CONTEXT_PROFILE")
        context_profile = ContextProfileDefinition.model_validate(profile.content.content)
        roles = self.current_roles(connection, current)
        if (
            context_profile.purpose != context.purpose
            or not roles.intersection(role.root for role in definition.allowed_roles)
            or not roles.intersection(role.root for role in context_profile.allowed_roles)
        ):
            raise PermissionError("当前岗位或用途与 Skill 及上下文的发布范围不一致")
        files = records.read_published_skill_inventory(
            connection, current, binding.skill.revision_id,
        )
        if skill_files_checksum(files) != binding.files_checksum:
            raise PermissionError("Skill 包内文件与发布摘要不一致")
        return binding, definition, context_profile, files

    def load(
        self, connection: Connection, context: TrustedExecutionContext,
        bindings: tuple[SkillBinding, ...], skill_id: UUID,
        *, file_paths: tuple[str, ...] = (),
    ) -> ResolvedSkill:
        if "SKILL.md" in file_paths or len(set(file_paths)) != len(file_paths):
            raise ValueError("请求的 Skill 文件路径重复")
        binding, definition, profile, files = self._read(connection, context, bindings, skill_id)
        entry = self._file(
            connection, context, binding.skill, definition, profile, files, "SKILL.md",
        )
        if entry.encoding is not Encoding.UTF8 or entry.media_type != "text/markdown":
            raise ValueError("Skill 入口必须是 UTF-8 Markdown 文件")
        selected = tuple(
            self._file(connection, context, binding.skill, definition, profile, files, path)
            for path in file_paths
        )
        return ResolvedSkill(definition, profile, entry, selected)

    def load_workflow(
        self, connection: Connection, context: TrustedExecutionContext, binding: SkillBinding,
    ) -> ResolvedSkill:
        scope(connection, context)
        current = self._authorize(connection, context, binding.skill.asset_id, "skill.read")
        self._authorize(
            connection, current, binding.context_profile.asset_id, "context_profile.read",
        )
        return self.load(connection, current, (binding,), binding.skill.asset_id)

    def read_file(
        self, connection: Connection, context: TrustedExecutionContext,
        bindings: tuple[SkillBinding, ...], skill_id: UUID, path: str,
    ) -> AssetPackageFile:
        binding, definition, profile, files = self._read(connection, context, bindings, skill_id)
        return self._file(connection, context, binding.skill, definition, profile, files, path)

    def _file(
        self, connection: Connection, context: TrustedExecutionContext,
        skill: SkillAssetVersion, definition: SkillDefinition,
        profile: ContextProfileDefinition,
        files: list[AssetPackageFileDescriptor], path: str,
    ) -> AssetPackageFile:
        descriptor = next((item for item in files if item.path == path), None)
        if descriptor is None:
            raise LookupError("Skill 发布包中没有该文件")
        if descriptor.resource_id != skill.asset_id:
            authorize_external_skill_file(
                self.assets, connection, context, definition, profile, descriptor,
            )
        file = records.read_published_skill_file(connection, context, skill.revision_id, path)
        if file.model_dump(exclude={"content"}) != descriptor.model_dump():
            raise ValueError("Skill 文件与固定清单不一致")
        verify_skill_file_contents(file)
        return file
