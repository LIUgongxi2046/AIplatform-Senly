from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from senly.contracts.registry import SchemaRegistry


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_id: str = Field(pattern="^[a-z][a-z0-9_]*$")
    operation_id: str = Field(min_length=1)
    permission: str = Field(min_length=1)
    timeout_ms: int = Field(gt=0)
    input_schema: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)
    result_schema: str = Field(min_length=1)
    side_effect: Literal["READ", "PLATFORM_WRITE", "EXTERNAL_WRITE"]
    extra_validation: tuple[str, ...] = Field(min_length=1)


class ToolCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"]
    schema_id: str = Field(min_length=1)
    tools: tuple[ToolDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_tools(self) -> Self:
        identifiers = [tool.tool_id for tool in self.tools]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("工具目录包含重复tool_id")
        return self

    def verify_schemas(self, registry: SchemaRegistry) -> None:
        for tool in self.tools:
            registry.require_schema_references(
                [
                    self.schema_id + "#/$defs/" + tool.input_schema,
                    self.schema_id + "#/$defs/" + tool.output_schema,
                ]
            )
            registry.require_schema_references([tool.result_schema])
