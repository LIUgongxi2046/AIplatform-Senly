from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, JsonValue
from sqlalchemy.engine import Connection

from senly.contracts.governance_upgrade_models import (
    QueryOntologyGraphInput,
    StageOntologyActionInput,
    TraverseOntologyLinksInput,
)
from senly.identity.models import TrustedExecutionContext
from senly.ontology.graph import OntologyGraph
from senly.ontology.service import OntologyFailure

type ReadTool = Literal["query_ontology_graph", "traverse_ontology_links"]
ONTOLOGY_TOOLS = frozenset({
    "query_ontology_graph", "traverse_ontology_links", "stage_ontology_action",
})


class OntologyToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_id: Literal["query_ontology_graph", "traverse_ontology_links", "stage_ontology_action"]
    arguments: dict[str, JsonValue]


class ActionProposalIntent(StageOntologyActionInput):
    pass


def read_ontology(connection: Connection, context: TrustedExecutionContext,
                  tool_id: ReadTool, arguments: dict[str, JsonValue]) -> dict[str, JsonValue]:
    if context.action != "object.read":
        raise PermissionError("当前身份缺少本体图谱读取授权")
    graph = OntologyGraph(connection.engine)
    if tool_id == "query_ontology_graph":
        request = QueryOntologyGraphInput.model_validate(arguments)
        result = graph.query_current(connection, context, request)
        if not result.records:
            raise OntologyFailure(
                422, "INSUFFICIENT_ONTOLOGY_EVIDENCE", "当前查询没有可用的本体证据",
            )
    else:
        traversal = TraverseOntologyLinksInput.model_validate(arguments)
        result = graph.traverse_current(connection, context, traversal)
        if not result.paths:
            raise OntologyFailure(
                422, "INSUFFICIENT_ONTOLOGY_EVIDENCE", "当前节点没有可用的关系证据",
            )
    return result.model_dump(mode="json")


def read_resource(tool_id: ReadTool, arguments: dict[str, JsonValue], application_id: UUID) -> UUID:
    if tool_id == "traverse_ontology_links":
        return TraverseOntologyLinksInput.model_validate(arguments).start_object_id
    return application_id
