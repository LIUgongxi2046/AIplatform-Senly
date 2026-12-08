from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from senly.contracts.catalog import ToolCatalog, ToolDefinition
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest


class AgentRole(StrEnum):
    EXPLORE = "Explore"
    PLAN = "Plan"
    EXECUTE = "Execute"
    VERIFICATION = "Verification"


class AgentToolPublication(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: AgentRole
    catalog_digest: str = Field(pattern="^[a-f0-9]{64}$")
    tool_ids: tuple[str, ...]

    @model_validator(mode="after")
    def check_unique_tools(self) -> Self:
        if len(set(self.tool_ids)) != len(self.tool_ids):
            raise ValueError("发布步骤的工具编号重复")
        return self


_EXPLORE_TOOLS = frozenset({
    "retrieve_knowledge", "read_reference", "query_metric", "query_business_object",
    "query_ontology_graph", "traverse_ontology_links",
})
_ONTOLOGY_UPGRADE_TOOLS = frozenset({
    "query_ontology_graph", "traverse_ontology_links", "stage_ontology_action",
})
_BASELINE_CATALOG_DIGEST = "3f0ea2f52ccb1b169f7ab442a3808509fc65c7bcae208e0762b62d2d6cb1a6f6"


class ToolRegistry:
    def __init__(self, catalog: ToolCatalog, schemas: SchemaRegistry) -> None:
        self.schema_id = catalog.schema_id
        self.schemas = schemas.for_resource(catalog.schema_id)
        catalog.verify_schemas(self.schemas)
        self.catalog_digest = parameter_digest(catalog.model_dump(mode="json"))
        self._tools = {tool.tool_id: tool for tool in catalog.tools}
        self._tool_ids_by_digest = {self.catalog_digest: frozenset(self._tools)}
        if _ONTOLOGY_UPGRADE_TOOLS <= self._tools.keys():
            baseline_tools = tuple(
                tool for tool in catalog.tools if tool.tool_id not in _ONTOLOGY_UPGRADE_TOOLS
            )
            baseline = catalog.model_copy(update={"tools": baseline_tools})
            if parameter_digest(baseline.model_dump(mode="json")) == _BASELINE_CATALOG_DIGEST:
                self._tool_ids_by_digest[_BASELINE_CATALOG_DIGEST] = frozenset(
                    tool.tool_id for tool in baseline_tools
                )

    def bind(self, role: AgentRole, tool_ids: tuple[str, ...]) -> AgentToolPublication:
        publication = AgentToolPublication(
            role=role, catalog_digest=self.catalog_digest, tool_ids=tool_ids,
        )
        for tool_id in publication.tool_ids:
            self.resolve(publication, tool_id)
        return publication

    def resolve(self, publication: AgentToolPublication, tool_id: str) -> ToolDefinition:
        allowed = self._tool_ids_by_digest.get(publication.catalog_digest)
        if allowed is None:
            raise PermissionError("当前工具目录与发布版本不一致")
        if tool_id not in allowed or tool_id not in publication.tool_ids:
            raise PermissionError("当前步骤未发布该工具")
        tool = self._tools[tool_id]
        if (
            publication.role is AgentRole.PLAN
            or (
                publication.role is AgentRole.EXPLORE
                and (tool_id not in _EXPLORE_TOOLS or tool.side_effect != "READ")
            )
            or (publication.role is AgentRole.VERIFICATION and tool.side_effect != "READ")
        ):
            raise PermissionError("当前角色不能调用该工具")
        return tool

    def validate_input(self, tool: ToolDefinition, payload: JsonValue) -> None:
        reference = self.schemas.definition_reference(tool.input_schema)
        self.schemas.validate_reference(reference, payload)

    def accepts_input(self, tool: ToolDefinition, payload: JsonValue) -> bool:
        reference = self.schemas.definition_reference(tool.input_schema)
        return self.schemas.is_valid_reference(reference, payload)

    def validate_result(self, tool: ToolDefinition, payload: JsonValue) -> None:
        reference = self.schemas.definition_reference(tool.result_schema)
        self.schemas.validate_reference(reference, payload)
