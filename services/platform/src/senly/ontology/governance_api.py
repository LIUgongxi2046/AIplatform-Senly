from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine

from senly.contracts.core_models import Kind1, WaitDecision1, WaitDecisionInput
from senly.contracts.governance_upgrade_models import (
    ActionProposal,
    ActionProposalDecisionInput,
    LineageEdge,
    OntologyPack,
    QueryOntologyGraphInput,
    SecurityMarkingRule,
    SecuritySimulationRequest,
    TraverseOntologyLinksInput,
    UpstreamKind,
)
from senly.identity.application import bearer
from senly.identity.models import TrustedExecutionContext
from senly.ontology.governance import (
    Definition,
    Family,
    OntologyGovernance,
    check_scope,
    pack_digest,
    require_version,
)
from senly.ontology.governance_store import scoped, table, transaction
from senly.ontology.graph import OntologyGraph, SourceLinkInput, SourceObjectInput
from senly.ontology.proposals import proposal_business_summary, proposal_view
from senly.ontology.security_markings import SecurityMarkings
from senly.ontology.service import OntologyFailure
from senly.ontology.starter_pack import inventory_exception_pack

Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
type Authorize = Callable[
    [Request, HTTPAuthorizationCredentials | None, UUID, str], TrustedExecutionContext,
]
Version = Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]

COLLECTION = UUID(int=0)


class PackImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pack: OntologyPack
    source_mapping: dict[str, UUID]


class LineageImpact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: UpstreamKind
    resource_id: UUID
    revision: Annotated[str, Field(min_length=1, max_length=64, pattern=r"\S")]


class LineageRevalidation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upstream_revision: Annotated[str, Field(min_length=1, max_length=64, pattern=r"\S")]
    downstream_revision: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
    evaluation_id: UUID


def governance_routes(engine: Engine, authorize: Authorize) -> APIRouter:
    router = APIRouter(prefix="/api/v1/ontology", tags=["Ontology Governance"])
    service = OntologyGovernance(engine)
    markings = SecurityMarkings(engine, service)
    graph = OntologyGraph(engine)

    def read_context(request: Request, credentials: Credentials) -> TrustedExecutionContext:
        return authorize(request, credentials, COLLECTION, "business_object.read")

    def write_context(request: Request, credentials: Credentials) -> TrustedExecutionContext:
        return authorize(request, credentials, COLLECTION, "business_object.publish")

    Read = Annotated[TrustedExecutionContext, Depends(read_context)]
    Write = Annotated[TrustedExecutionContext, Depends(write_context)]

    @router.get("/legacy-types")
    def legacy(context: Read) -> list[dict]:
        return service.legacy(context)

    @router.get("/packs/starter")
    def starter(context: Read) -> OntologyPack:
        return inventory_exception_pack()

    @router.post("/packs/export")
    def export_pack(context: Read) -> OntologyPack:
        document = {
            "pack_id": "senly-ontology-export", "version": "1.0.0",
            "schema_standard": "senly-ontology-v2", "contains_credentials": False,
            **{
                key: [item.model_dump(mode="json") for item in service.definitions(context, family)]
                for key, family in (
                    ("object_types", "types"), ("link_types", "links"),
                    ("interfaces", "interfaces"), ("action_types", "action-types"),
                )
            },
        }
        if not document["object_types"]:
            raise OntologyFailure(422, "ONTOLOGY_PACK_EMPTY", "当前范围没有可导出对象")
        return OntologyPack.model_validate(document | {"package_digest": pack_digest(document)})

    @router.post("/packs/import", status_code=201)
    def import_pack(body: PackImport, context: Write, request: Request,
                    credentials: Credentials) -> list[Definition]:
        for source in set(body.source_mapping.values()):
            source_context = authorize(request, credentials, source, "source_connection.read")
            check_scope(context, source_context.environment_id, source_context.organization_id)
        if body.pack.interfaces and body.source_mapping:
            authorize(request, credentials, context.environment_id, "ontology.interface.manage")
        return service.import_pack(context, body.pack, body.source_mapping)

    @router.get("/markings")
    def list_markings(context: Write) -> list[SecurityMarkingRule]:
        return markings.list_rules(context)

    @router.post("/markings", status_code=201)
    def add_marking(body: SecurityMarkingRule, context: Write) -> SecurityMarkingRule:
        return markings.save(context, body, None)

    @router.patch("/markings/{key}")
    def edit_marking(key: UUID, body: SecurityMarkingRule, context: Write,
                     if_match: Version = "") -> SecurityMarkingRule:
        return markings.save(context, body, if_match, key)

    @router.post("/markings/simulate")
    def simulate_markings(body: SecuritySimulationRequest, context: Write):
        return markings.simulate(context, body)

    @router.post("/graph/query", operation_id="queryOntologyGraph")
    def query_graph(body: QueryOntologyGraphInput, request: Request, credentials: Credentials):
        context = authorize(request, credentials, COLLECTION, "object.read")
        return graph.query(context, body)

    @router.post("/graph/traverse", operation_id="traverseOntologyLinks")
    def traverse_graph(
        body: TraverseOntologyLinksInput, request: Request, credentials: Credentials,
    ):
        context = authorize(request, credentials, COLLECTION, "object.read")
        return graph.traverse(context, body)

    @router.put("/sources/{source_id}/objects/{key}", status_code=204)
    def synchronize_object(source_id: UUID, key: UUID, body: SourceObjectInput, request: Request,
                           credentials: Credentials) -> Response:
        context = authorize(request, credentials, source_id, "ontology.source.synchronize")
        graph.synchronize(context, source_id, key, body)
        return Response(status_code=204)

    @router.post("/sources/{source_id}/links", status_code=204)
    def synchronize_link(source_id: UUID, body: SourceLinkInput, request: Request,
                         credentials: Credentials) -> Response:
        context = authorize(request, credentials, source_id, "ontology.source.synchronize")
        graph.synchronize_link(context, source_id, body)
        return Response(status_code=204)

    @router.get("/lineage")
    def lineage(context: Read, kind: UpstreamKind | None = None,
                resource_id: UUID | None = None) -> list[LineageEdge]:
        if (kind is None) != (resource_id is None):
            raise OntologyFailure(
                422, "ONTOLOGY_LINEAGE_ORIGIN_REQUIRED", "需要同时提供起点类别与标识",
            )
        return service.lineage(context, kind.value if kind is not None else None, resource_id)

    @router.post("/lineage", status_code=201)
    def add_lineage(body: LineageEdge, context: Write) -> LineageEdge:
        return service.add_edge(context, body)

    @router.post("/lineage/impact")
    def mark_lineage_impact(body: LineageImpact, context: Write) -> list[LineageEdge]:
        return service.impact(context, body.kind.value, body.resource_id, body.revision)

    @router.post("/lineage/{edge_id}/revalidate")
    def revalidate_lineage(
        edge_id: UUID, body: LineageRevalidation, request: Request, credentials: Credentials,
    ) -> LineageEdge:
        context = authorize(request, credentials, edge_id, "ontology.lineage.revalidate")
        return service.revalidate_application(
            context, edge_id, body.upstream_revision, body.downstream_revision, body.evaluation_id,
        )

    def _sanitized_proposal(
        connection, context: TrustedExecutionContext, row,
    ) -> tuple[dict[str, object], ActionProposal]:
        summary, sanitized_params = proposal_business_summary(connection, context, row)
        latest = row["latest_source_version"] if "latest_source_version" in row else None
        proposal = proposal_view(row).model_copy(update={
            "current_source_version": str(latest or row["current_source_version"]),
            "parameters": sanitized_params,
        })
        return summary, proposal

    @router.get("/proposals")
    def proposals(context: Read) -> list[ActionProposal]:
        with transaction(engine, context) as connection:
            relation = table(connection, "action_proposal")
            objects = table(connection, "source_object")
            version = select(objects.c.source_version).where(
                *scoped(objects, context), objects.c.valid_until.is_(None),
                objects.c.object_id == relation.c.target_object_id,
            ).scalar_subquery().label("latest_source_version")
            rows = connection.execute(select(relation, version).where(
                *scoped(relation, context), relation.c.approver_id == context.executor_id,
            ).order_by(relation.c.updated_at.desc())).mappings().all()
            return [_sanitized_proposal(connection, context, row)[1] for row in rows]

    def owned_proposal(context: TrustedExecutionContext, key: UUID):
        with transaction(engine, context) as connection:
            relation = table(connection, "action_proposal")
            row = connection.execute(select(relation).where(
                *scoped(relation, context), relation.c.proposal_id == key,
            )).mappings().one_or_none()
            if row is None or row["approver_id"] != context.executor_id:
                raise OntologyFailure(403, "ONTOLOGY_SCOPE_DENIED", "当前员工无权处理此提案")
            return row

    @router.get("/proposals/{key}")
    def proposal_detail(key: UUID, context: Read):
        with transaction(engine, context) as connection:
            relation = table(connection, "action_proposal")
            objects = table(connection, "source_object")
            latest_version = select(objects.c.source_version).where(
                *scoped(objects, context), objects.c.valid_until.is_(None),
                objects.c.object_id == relation.c.target_object_id,
            ).scalar_subquery().label("latest_source_version")
            row = connection.execute(select(relation, latest_version).where(
                *scoped(relation, context), relation.c.proposal_id == key,
            )).mappings().one_or_none()
            if row is None or row["approver_id"] != context.executor_id:
                raise OntologyFailure(403, "ONTOLOGY_SCOPE_DENIED", "当前员工无权处理此提案")
            summary, proposal = _sanitized_proposal(connection, context, row)
            return {
                "proposal": proposal,
                "decision_reason": row["decision_reason"],
                "business_summary": summary,
            }

    @router.post("/proposals/{key}/decision", operation_id="decideOntologyProposal")
    def decide_proposal(key: UUID, body: ActionProposalDecisionInput,
                        context: Read, request: Request,
                        credentials: Credentials, background: BackgroundTasks,
                        if_match: Version = "", idempotency_key: Annotated[str, Header(
                            alias="Idempotency-Key", min_length=1, max_length=128,
                        )] = "") -> ActionProposal:
        row = owned_proposal(context, key)
        require_version(if_match, row["version"])
        if body.expected_version != str(row["version"]):
            raise OntologyFailure(409, "VERSION_CONFLICT", "提案版本已经更新")
        if row["state"] != "ApprovalPending" or row["wait_id"] is None:
            raise OntologyFailure(409, "ONTOLOGY_PROPOSAL_STATE", "当前动作提案无法提交审批决定")
        decide = getattr(request.app.state, "decide_registered_wait", None)
        if decide is None:
            raise OntologyFailure(503, "ONTOLOGY_APPROVAL_UNAVAILABLE", "原审批运行服务不可用")
        kind = Kind1.APPROVE if body.decision.value == "Approved" else Kind1.REJECT
        dispatcher = getattr(request.app.state, "ontology_dispatch", None)
        if kind is Kind1.APPROVE and dispatcher is None:
            raise OntologyFailure(503, "ONTOLOGY_ACTION_UNAVAILABLE", "CP03 写回服务不可用")
        decide(request, row["wait_id"], WaitDecisionInput(
            decision=WaitDecision1(kind=kind), parameter_hash=row["params_digest"],
            expected_version="1", evidence_refs=[],
        ), idempotency_key, reason=body.reason)
        decided_row = owned_proposal(context, key)
        raw_proposal = proposal_view(decided_row)
        if (raw_proposal.state.value == "Approved" and dispatcher is not None
                and not getattr(request.app.state, "ontology_dispatch_background", False)):
            background.add_task(dispatcher.dispatch, raw_proposal, context, lambda tool: authorize(
                request, credentials, tool, "tool.invoke",
            ), {name: request.headers[name]
                for name in ("authorization",) if name in request.headers})
        with transaction(engine, context) as connection:
            _, sanitized = _sanitized_proposal(connection, context, decided_row)
        return sanitized

    @router.post("/proposals/{key}/query-action", operation_id="queryOntologyAction")
    def query_action(key: UUID, context: Read, request: Request,
                     if_match: Version = "") -> ActionProposal:
        row = owned_proposal(context, key)
        require_version(if_match, row["version"])
        if row["cp03_action_id"] is None:
            raise OntologyFailure(
                409, "ONTOLOGY_ORIGINAL_ACTION_MISSING", "当前提案缺少原 CP03 动作编号",
            )
        dispatcher = getattr(request.app.state, "ontology_dispatch", None)
        if dispatcher is None:
            raise OntologyFailure(503, "ONTOLOGY_ACTION_UNAVAILABLE", "原 CP03 动作读取服务不可用")
        queried = dispatcher.query_action(proposal_view(row), context)
        with transaction(engine, context) as connection:
            relation = table(connection, "action_proposal")
            refreshed = connection.execute(select(relation).where(
                *scoped(relation, context), relation.c.proposal_id == key,
            )).mappings().one()
            _, sanitized = _sanitized_proposal(connection, context, refreshed)
        return queried.model_copy(update={"parameters": sanitized.parameters})

    @router.get("/{family}")
    def list_definitions(family: Family, context: Read) -> list[Definition]:
        return service.definitions(context, family)

    @router.get("/{family}/{key}")
    def read_definition(family: Family, key: UUID, context: Read, response: Response) -> Definition:
        result = service.read(context, family, key)
        response.headers["ETag"] = f'"{result.version}"'
        return result

    @router.post("/{family}", status_code=201)
    def create_definition(family: Family, body: Definition, context: Write, request: Request,
                          credentials: Credentials) -> Definition:
        if family == "interfaces":
            authorize(request, credentials, context.environment_id, "ontology.interface.manage")
        return service.create(context, family, body)

    @router.patch("/{family}/{key}")
    def edit_definition(family: Family, key: UUID, body: Definition, context: Write,
                        request: Request, credentials: Credentials,
                        if_match: Version = "") -> Definition:
        if family == "interfaces":
            authorize(request, credentials, context.environment_id, "ontology.interface.manage")
        return service.edit(context, family, key, body, if_match)

    @router.delete("/interfaces/{key}", status_code=204)
    def delete_interface(key: UUID, context: Write, request: Request,
                         credentials: Credentials, if_match: Version = "") -> Response:
        authorize(request, credentials, context.environment_id, "ontology.interface.manage")
        service.delete_interface(context, key, if_match)
        return Response(status_code=204)

    @router.post("/{family}/{key}/publish")
    def publish_definition(family: Family, key: UUID, context: Write,
                           if_match: Version = "") -> Definition:
        return service.change_status(context, family, key, if_match, "Published")

    @router.post("/{family}/{key}/disable")
    def disable_definition(family: Family, key: UUID, context: Write,
                           if_match: Version = "") -> Definition:
        return service.change_status(context, family, key, if_match, "Disabled")

    return router
