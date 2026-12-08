from collections import deque
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import bindparam, select, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, insert
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.types import Text

from senly.contracts.governance_upgrade_models import (
    EvidenceState,
    EvidenceState1,
    ObjectTypeDefinition,
    QueryOntologyGraphInput,
    QueryOntologyGraphOutput,
    TraverseOntologyLinksInput,
    TraverseOntologyLinksOutput,
)
from senly.identity.models import TrustedExecutionContext
from senly.ontology.governance import OntologyGovernance, definition_view
from senly.ontology.governance_store import lock_graph, scoped, table, transaction
from senly.ontology.security_markings import (
    SecurityMarkings,
    allows,
    property_projection,
    security_denied,
)
from senly.ontology.service import OntologyFailure

MAX_RECORDS = 100
MAX_EDGES = 200
PROPERTY_SCHEMAS = {
    "uuid": {"type": "string", "format": "uuid"},
    "string": {"type": "string"},
    "integer": {"type": "integer"},
    "decimal": {"type": "string", "pattern": r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$"},
    "boolean": {"type": "boolean"},
    "date": {"type": "string", "format": "date"},
    "datetime": {"type": "string", "format": "date-time"},
    "json_object": {"type": "object"},
}


class SourceObjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_type_id: UUID
    source_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
    store_scope_id: UUID | None
    legal_scope_id: UUID | None
    properties: dict[str, JsonValue]
    valid_from: AwareDatetime


class SourceLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_object_id: UUID
    source_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
    link_type_id: UUID
    target_object_id: UUID
    target_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]


def scope_values(context: TrustedExecutionContext) -> dict:
    return {"environment_id": context.environment_id, "organization_id": context.organization_id}


def active_source(
    connection: Connection, context: TrustedExecutionContext, source_id: UUID,
) -> None:
    allowed = connection.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM data.source_connection
        WHERE environment_id = :environment AND organization_id = :organization
          AND resource_id = :source AND status = 'NORMAL' AND validation_state = 'PASSED')
    """), {"environment": str(context.environment_id), "organization": str(context.organization_id),
            "source": source_id})
    if not allowed:
        raise OntologyFailure(422, "SOURCE_MAPPING_MISSING", "目标数据源无效或尚未通过校验")


def roles_and_scopes(connection: Connection, context: TrustedExecutionContext):
    actors = {context.initiator_id, context.executor_id}
    current = connection.execute(text("""
        SELECT action, resource_id FROM identity.resource_grant
        WHERE environment_id = :environment_id AND organization_id = :organization_id
          AND principal_id = ANY(:principals) AND purpose = :purpose AND revoked_at IS NULL
          AND valid_from <= statement_timestamp() AND valid_until > statement_timestamp()
          AND (action IN ('ontology.store.read', 'ontology.legal_entity.read')
               OR starts_with(action, 'ontology.role.'))
        GROUP BY action, resource_id HAVING count(DISTINCT principal_id) = :count
    """).bindparams(bindparam("principals", type_=ARRAY(PG_UUID))), {
        **scope_values(context), "principals": list(actors), "purpose": context.purpose,
        "count": len(actors),
    }).all()
    roles = {action.removeprefix("ontology.role.") for action, resource in current
             if action.startswith("ontology.role.") and resource == context.organization_id}
    stores = {resource for action, resource in current if action == "ontology.store.read"}
    legal = {resource for action, resource in current if action == "ontology.legal_entity.read"}
    return roles, stores, legal


def _scope_guard(row: RowMapping, stores: set[UUID], legal: set[UUID]) -> None:
    if ((row["store_scope_id"] is not None and row["store_scope_id"] not in stores)
            or (row["legal_scope_id"] is not None and row["legal_scope_id"] not in legal)):
        raise security_denied()


def read_source_version(connection: Connection, context: TrustedExecutionContext, key: UUID,
                        version: str | None = None, *, lock: bool = False) -> RowMapping:
    relation = table(connection, "source_object")
    current = relation.c.valid_until.is_(None)
    if version is not None:
        current = relation.c.source_version == int(version)
    statement = select(
        relation.c.object_id, relation.c.source_id, relation.c.source_version,
        relation.c.object_type_id, relation.c.store_scope_id, relation.c.legal_scope_id,
        relation.c.valid_from, relation.c.valid_until,
    ).where(*scoped(relation, context), relation.c.object_id == key, current)
    if lock:
        statement = statement.with_for_update()
    record = connection.execute(statement).mappings().one_or_none()
    if record is None:
        raise OntologyFailure(404, "ONTOLOGY_OBJECT_NOT_FOUND", "当前范围没有对应对象版本")
    return record


class OntologyGraph:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.governance = OntologyGovernance(engine)
        self.markings = SecurityMarkings(engine, self.governance)

    def query(self, context: TrustedExecutionContext,
              request: QueryOntologyGraphInput) -> QueryOntologyGraphOutput:
        with transaction(self.engine, context) as connection:
            return self.query_current(connection, context, request)

    def query_current(self, connection: Connection, context: TrustedExecutionContext,
                      request: QueryOntologyGraphInput) -> QueryOntologyGraphOutput:
        roles, stores, legal = roles_and_scopes(connection, context)
        rules = self.markings.read_rules(connection, context)
        types = table(connection, "strong_object_type")
        row = connection.execute(select(types).where(
            *scoped(types, context), types.c.code == request.object_type_ref,
            types.c.status == "Published",
        ).order_by(types.c.updated_at.desc(), types.c.object_type_id).limit(1)
        ).mappings().one_or_none()
        if row is None:
            raise OntologyFailure(
                404, "ONTOLOGY_TYPE_NOT_FOUND", "当前范围没有对应的已发布对象类型",
            )
        definition = ObjectTypeDefinition.model_validate(definition_view("types", row).model_dump())
        visible, hidden = property_projection(definition, rules, roles)
        requested = list(dict.fromkeys(field.root for field in request.property_fields))
        if (set(requested) | request.filters.keys()) - (set(visible) | set(hidden)):
            raise OntologyFailure(422, "ONTOLOGY_PROPERTY_UNKNOWN", "请求包含未登记的对象属性")
        if request.filters.keys() - set(visible):
            raise security_denied()
        fields = [field for field in requested if field in visible]
        redacted = [field for field in requested if field in hidden]
        objects = connection.execute(text("""
            SELECT object.object_id, object.source_version,
                   COALESCE(view.fields, '{}'::jsonb) AS fields
            FROM ontology.source_object object
            LEFT JOIN LATERAL (
                SELECT jsonb_object_agg(field.key, field.value) AS fields
                FROM jsonb_each(object.properties) field WHERE field.key = ANY(:fields)
            ) view ON true
            WHERE object.environment_id = :environment_id
              AND object.organization_id = :organization_id
              AND object.object_type_id = :type_id AND object.valid_from <= :as_of
              AND (object.valid_until IS NULL OR object.valid_until > :as_of)
              AND (object.store_scope_id IS NULL OR object.store_scope_id = ANY(:stores))
              AND (object.legal_scope_id IS NULL OR object.legal_scope_id = ANY(:legal))
              AND object.properties @> :filters
            ORDER BY object.object_id LIMIT :maximum
        """).bindparams(
            bindparam("fields", type_=ARRAY(Text)), bindparam("stores", type_=ARRAY(PG_UUID)),
            bindparam("legal", type_=ARRAY(PG_UUID)), bindparam("filters", type_=JSONB),
        ), {**scope_values(context), "type_id": definition.object_type_id,
            "as_of": request.as_of or datetime.now(UTC), "fields": fields, "stores": list(stores),
            "legal": list(legal), "maximum": MAX_RECORDS, "filters": request.filters}).mappings()
        records = [{"object_id": str(record["object_id"]),
                    "source_version": str(record["source_version"]),
                    "properties": record["fields"]} for record in objects]
        return QueryOntologyGraphOutput(
            object_type_ref=definition.code, records=records, redacted_fields=redacted,
            evidence_state=EvidenceState.PARTIAL_REDACTED if redacted else (
                EvidenceState.COMPLETE if records else EvidenceState.EMPTY
            ),
        )

    def traverse(self, context: TrustedExecutionContext,
                 request: TraverseOntologyLinksInput) -> TraverseOntologyLinksOutput:
        with transaction(self.engine, context) as connection:
            return self.traverse_current(connection, context, request)

    def traverse_current(self, connection: Connection, context: TrustedExecutionContext,
                         request: TraverseOntologyLinksInput) -> TraverseOntologyLinksOutput:
        roles, stores, legal = roles_and_scopes(connection, context)
        rules = self.markings.read_rules(connection, context)
        start = read_source_version(
            connection, context, request.start_object_id, request.start_version,
        )
        _scope_guard(start, stores, legal)
        start_type = self.governance._get(connection, context, "types", start["object_type_id"])
        if start["valid_until"] is not None or start_type["status"] != "Published":
            raise OntologyFailure(409, "ONTOLOGY_VERSION_CONFLICT", "起点来源版本已更新")
        if not all(allows(rules, "OBJECT", ref, roles)
                   for ref in (start_type["code"], str(start["object_type_id"]))):
            raise security_denied()
        refs = [ref.root for ref in request.link_type_refs]
        outgoing = text("""
            SELECT edge.target_object_id, edge.target_version, target.object_type_id,
                   target.store_scope_id, target.legal_scope_id, link.link_type_id,
                   link.code, definition.code AS target_type
            FROM ontology.source_link edge
            JOIN ontology.source_object target ON target.environment_id = edge.environment_id
                AND target.organization_id = edge.organization_id
                AND target.object_id = edge.target_object_id
                AND target.source_version = edge.target_version AND target.valid_until IS NULL
            JOIN ontology.strong_link_type link ON link.environment_id = edge.environment_id
                AND link.organization_id = edge.organization_id
                AND link.link_type_id = edge.link_type_id
                AND link.status = 'Published'
            JOIN ontology.strong_object_type definition
                ON definition.environment_id = target.environment_id
                AND definition.organization_id = target.organization_id
                AND definition.object_type_id = target.object_type_id
                AND definition.status = 'Published'
            WHERE edge.environment_id = :environment_id AND edge.organization_id = :organization_id
              AND edge.source_object_id = :object_id AND edge.source_version = :version
              AND (link.code = ANY(:refs) OR link.link_type_id::text = ANY(:refs))
            ORDER BY edge.link_type_id, edge.target_object_id LIMIT :maximum
        """).bindparams(bindparam("refs", type_=ARRAY(Text)))
        initial = (request.start_object_id, int(request.start_version))
        pending = deque([(initial, ())])
        visited = {initial}
        paths: list[dict] = []
        while pending:
            (object_id, version), chain = pending.popleft()
            if len(chain) == request.max_depth:
                continue
            for row in connection.execute(outgoing, {
                **scope_values(context), "object_id": object_id,
                    "version": version, "refs": refs, "maximum": MAX_EDGES + 1}).mappings():
                _scope_guard(row, stores, legal)
                if not (all(allows(rules, "LINK", ref, roles)
                            for ref in (row["code"], str(row["link_type_id"]))) and
                        all(allows(rules, "OBJECT", ref, roles)
                            for ref in (row["target_type"], str(row["object_type_id"])))):
                    raise security_denied()
                if len(paths) == MAX_EDGES:
                    raise OntologyFailure(
                        422, "ONTOLOGY_TRAVERSAL_LIMIT", "查询关系超过当前遍历上限",
                    )
                next_chain = (*chain, {
                    "link_type": row["code"], "object_id": str(row["target_object_id"]),
                                      "source_version": str(row["target_version"])})
                paths.append({
                    "start_object_id": str(request.start_object_id), "hops": list(next_chain),
                })
                next_node = (row["target_object_id"], row["target_version"])
                if next_node not in visited:
                    pending.append((next_node, next_chain))
                    visited.add(next_node)
        return TraverseOntologyLinksOutput(
            paths=paths, truncated_reasons=[],
            evidence_state=EvidenceState1.COMPLETE if paths else EvidenceState1.EMPTY,
        )

    def synchronize(self, context: TrustedExecutionContext, source_id: UUID, key: UUID,
                    body: SourceObjectInput) -> None:
        if (context.action, context.resource_id) != ("ontology.source.synchronize", source_id):
            raise security_denied()
        if body.valid_from > datetime.now(UTC):
            raise OntologyFailure(
                422, "ONTOLOGY_PROPERTY_INVALID", "来源版本生效时间不能晚于采集时间",
            )
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            active_source(connection, context, source_id)
            row = self.governance._get(connection, context, "types", body.object_type_id)
            fields = row["properties_schema"]["properties"]
            bindings = row["properties_schema"]["source_bindings"]
            mapped_source = {
                bindings.get(field["source_column"].partition(".")[0]) for field in fields
            }
            if mapped_source != {str(source_id)} or row["status"] != "Published":
                raise OntologyFailure(
                    422, "SOURCE_MAPPING_MISSING", "对象定义尚未发布或数据源绑定不一致",
                )
            schema = {
                "type": "object", "additionalProperties": False,
                "properties": {
                    item["field_name"]: PROPERTY_SCHEMAS[item["data_type"]] for item in fields
                },
                "required": [item["field_name"] for item in fields if item["is_primary_key"]],
            }
            validator = Draft202012Validator(schema, format_checker=FormatChecker())
            if not validator.is_valid(body.properties):
                raise OntologyFailure(
                    422, "ONTOLOGY_PROPERTY_INVALID", "对象属性存在未知字段或缺少主键",
                )
            relation = table(connection, "source_object")
            conditions = [
                *scoped(relation, context), relation.c.object_id == key,
                relation.c.valid_until.is_(None),
            ]
            current = connection.execute(
                select(relation).where(*conditions).with_for_update(),
            ).mappings().one_or_none()
            version = int(body.source_version)
            if current is not None:
                if (
                    current["source_id"] != source_id
                    or current["object_type_id"] != body.object_type_id
                    or version <= current["source_version"]
                    or body.valid_from <= current["valid_from"]
                ):
                    raise OntologyFailure(
                        409, "ONTOLOGY_VERSION_CONFLICT", "对象来源或版本顺序不一致",
                    )
                connection.execute(relation.update().where(*conditions).values(valid_until=body.valid_from))
            connection.execute(relation.insert().values(
                **scope_values(context), **body.model_dump(exclude={"source_version"}),
                source_id=source_id, object_id=key, source_version=version,
            ))

    def synchronize_link(self, context: TrustedExecutionContext, source_id: UUID,
                         body: SourceLinkInput) -> None:
        if (context.action, context.resource_id) != ("ontology.source.synchronize", source_id):
            raise security_denied()
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            active_source(connection, context, source_id)
            source = read_source_version(
                connection, context, body.source_object_id, body.source_version,
            )
            target = read_source_version(
                connection, context, body.target_object_id, body.target_version,
            )
            definition = self.governance._get(connection, context, "links", body.link_type_id)
            if source["source_id"] != source_id:
                raise security_denied()
            if (definition["status"] != "Published" or
                    (source["object_type_id"], target["object_type_id"]) != (
                        definition["source_object_type_id"], definition["target_object_type_id"],
                    )):
                raise OntologyFailure(422, "ONTOLOGY_LINK_INVALID", "关系两端与已发布关系定义不符")
            relation = table(connection, "source_link")
            scope = [*scoped(relation, context), relation.c.link_type_id == body.link_type_id]
            uses_source = (relation.c.source_object_id == body.source_object_id) & (
                relation.c.source_version == int(body.source_version)
            )
            uses_target = (relation.c.target_object_id == body.target_object_id) & (
                relation.c.target_version == int(body.target_version)
            )
            cardinality = definition["cardinality"]
            if cardinality in {"ONE_TO_ONE", "MANY_TO_ONE"} and connection.scalar(
                select(relation.c.target_object_id)
                .where(*scope, uses_source, ~uses_target).limit(1)
            ) is not None:
                raise OntologyFailure(
                    409, "ONTOLOGY_LINK_CARDINALITY", "来源对象已关联该关系的目标",
                )
            if cardinality in {"ONE_TO_ONE", "ONE_TO_MANY"} and connection.scalar(
                select(relation.c.source_object_id)
                .where(*scope, uses_target, ~uses_source).limit(1)
            ) is not None:
                raise OntologyFailure(
                    409, "ONTOLOGY_LINK_CARDINALITY", "目标对象已关联该关系的来源",
                )
            connection.execute(insert(relation).values(
                **scope_values(context),
                **body.model_dump(exclude={"source_version", "target_version"}),
                source_version=int(body.source_version), target_version=int(body.target_version),
            ).on_conflict_do_nothing())
