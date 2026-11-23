from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class SkillAssetVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    asset_id: UUID
    revision_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    checksum: Digest


class SkillPermission(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    resource_id: UUID
    action: Annotated[str, Field(min_length=1, max_length=64)]


class SkillBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill: SkillAssetVersion
    context_profile: SkillAssetVersion
    files_checksum: Digest
    permissions: tuple[SkillPermission, ...]

    @model_validator(mode="after")
    def require_unique_permissions(self) -> Self:
        targets = {(item.resource_id, item.action) for item in self.permissions}
        if len(targets) != len(self.permissions):
            raise ValueError("Skill 发布清单包含重复的权限目标")
        return self
