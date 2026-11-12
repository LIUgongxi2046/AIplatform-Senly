from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DefinitionSchemaBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_id: str = Field(min_length=1)
    definition_version: UUID
    definition_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    source_schema_ref: str | None = Field(default=None, min_length=1)
    parameter_schema_ref: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def require_precise_schema(self) -> Self:
        if self.source_schema_ref is None and self.parameter_schema_ref is None:
            raise ValueError("定义版本必须绑定源字段或动作参数Schema")
        return self
