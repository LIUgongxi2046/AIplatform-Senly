from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

import rfc8785
from jsonschema import Draft202012Validator
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_upgrade_models import (
    ActionTypeDefinition,
    InterfaceDefinition,
    LineageEdge,
    LinkTypeDefinition,
    ObjectTypeDefinition,
    OntologyPack,
    SecurityMarkingRule,
)
from senly.contracts.quality_models import EvaluationExecutionReport
from senly.identity.models import TrustedExecutionContext
from senly.ontology.governance_store import (
    lock_graph,
    mark_dependency_revalidation,
    reachable,
    release_blocked,
    scoped,
    table,
    transaction,
)
from senly.ontology.service import OntologyFailure

type Definition = (
    ObjectTypeDefinition | LinkTypeDefinition | InterfaceDefinition | ActionTypeDefinition
)
type Family = Literal["types", "links", "interfaces", "action-types"]

FAMILIES = {
    "types": ("strong_object_type", "object_type_id", ObjectTypeDefinition),
    "links": ("strong_link_type", "link_type_id", LinkTypeDefinition),
    "interfaces": ("semantic_interface", "interface_id", InterfaceDefinition),
    "action-types": ("action_type_definition", "action_type_id", ActionTypeDefinition),
}


def check_scope(context: TrustedExecutionContext, environment: UUID, organization: UUID) -> None:
    if (environment, organization) != (context.environment_id, context.organization_id):
        raise OntologyFailure(403, "ONTOLOGY_SCOPE_DENIED", "当前身份无权操作目标范围")


def require_version(value: str, actual: int) -> None:
    if value != f'"{actual}"':
        if not value:
            raise OntologyFailure(428, "VERSION_REQUIRED", "需要当前 If-Match 版本")
        raise OntologyFailure(409, "VERSION_CONFLICT", "当前修订已更新")


def edge_view(row: RowMapping) -> LineageEdge:
    return LineageEdge.model_validate({key: row[key] for key in LineageEdge.model_fields})


def pack_digest(document: dict) -> str:
    return sha256(rfc8785.dumps(document)).hexdigest()


def definition_view(family: Family, row: RowMapping) -> Definition:
    model = FAMILIES[family][2]
    values = {name: row[name] for name in model.model_fields if name in row}
    values["version"] = str(row["version"])
    if family == "types":
        values["properties"] = row["properties_schema"]["properties"]
    return model.model_validate(values)


class OntologyGovernance:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def definitions(self, context: TrustedExecutionContext, family: Family) -> list[Definition]:
        with transaction(self.engine, context) as connection:
            relation = table(connection, FAMILIES[family][0])
            rows = connection.execute(select(relation).where(*scoped(relation, context))
                                      .order_by(relation.c.code)).mappings()
            return [definition_view(family, row) for row in rows]

    def legacy(self, context: TrustedExecutionContext) -> list[dict]:
        with transaction(self.engine, context) as connection:
            view = table(connection, "v_legacy_0142_object_readonly")
            columns = [
                view.c[name] for name in ("object_id", "identifier", "name", "revision", "status")
            ]
            return [dict(row) for row in connection.execute(
                select(*columns).where(*scoped(view, context)).order_by(view.c.identifier)
            ).mappings()]

    def read(self, context: TrustedExecutionContext, family: Family, key: UUID) -> Definition:
        with transaction(self.engine, context) as connection:
            return definition_view(family, self._get(connection, context, family, key))

    def _get(self, connection: Connection, context: TrustedExecutionContext, family: Family,
             key: UUID, *, lock: bool = False) -> RowMapping:
        name, id_column, _ = FAMILIES[family]
        relation = table(connection, name)
        statement = select(relation).where(*scoped(relation, context), relation.c[id_column] == key)
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OntologyFailure(404, "ONTOLOGY_DEFINITION_NOT_FOUND", "本体定义不存在")
        return row

    def create(
        self, context: TrustedExecutionContext, family: Family, body: Definition,
    ) -> Definition:
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            return self._insert(connection, context, family, body)

    def _values(self, context: TrustedExecutionContext, family: Family, body: Definition) -> dict:
        if not isinstance(body, FAMILIES[family][2]):
            raise OntologyFailure(422, "ONTOLOGY_DEFINITION_INVALID", "定义类别与路径不符")
        organization = (
            context.organization_id
            if isinstance(body, InterfaceDefinition) else body.organization_id
        )
        check_scope(context, body.environment_id, organization)
        values = body.model_dump(mode="json", exclude={"version"})
        if isinstance(body, ObjectTypeDefinition):
            if (body.mode.value != "StrongTyped" or len(body.name) > 200
                    or len(body.revision) > 64):
                raise OntologyFailure(
                    422, "ONTOLOGY_DEFINITION_INVALID", "强类型定义的模式或长度无效",
                )
            values["properties_schema"] = {
                "properties": values.pop("properties"), "source_bindings": {},
            }
        if isinstance(body, InterfaceDefinition) and len(body.name) > 200:
            raise OntologyFailure(422, "ONTOLOGY_DEFINITION_INVALID", "接口名称长度无效")
        return values

    def _insert(self, connection: Connection, context: TrustedExecutionContext,
                family: Family, body: Definition,
                source_bindings: dict | None = None) -> Definition:
        values = self._values(context, family, body)
        if values.get("status", "Draft") != "Draft" or body.version != "1":
            raise OntologyFailure(422, "ONTOLOGY_DRAFT_REQUIRED", "创建本体定义需要初始草稿")
        if source_bindings is not None and isinstance(body, ObjectTypeDefinition):
            values["properties_schema"]["source_bindings"] = source_bindings
        self._validate_references(connection, context, body, publish=False)
        relation = table(connection, FAMILIES[family][0])
        row = connection.execute(insert(relation).values(**values).on_conflict_do_nothing()
                                 .returning(relation)).mappings().one_or_none()
        if row is None:
            raise OntologyFailure(409, "ONTOLOGY_DEFINITION_EXISTS", "本体标识或修订已存在")
        return definition_view(family, row)

    def edit(self, context: TrustedExecutionContext, family: Family, key: UUID,
             body: Definition, expected: str) -> Definition:
        values = self._values(context, family, body)
        name, id_column, _ = FAMILIES[family]
        if values.pop(id_column) != str(key) or values.get("status", "Draft") != "Draft":
            raise OntologyFailure(
                422, "ONTOLOGY_DEFINITION_INVALID", "编辑请求需要原标识和草稿状态",
            )
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            row = self._get(connection, context, family, key, lock=True)
            require_version(expected, row["version"])
            if row.get("status", "Draft") != "Draft":
                raise OntologyFailure(409, "IMMUTABLE_REVISION", "已发布或停用的修订不可编辑")
            if body.code != row["code"] or values.get("revision") != row.get("revision"):
                raise OntologyFailure(
                    422, "ONTOLOGY_DEFINITION_INVALID", "标识和修订创建后不可修改",
                )
            self._validate_references(connection, context, body, publish=False)
            relation = table(connection, name)
            if isinstance(body, ObjectTypeDefinition):
                values["properties_schema"]["source_bindings"] = (
                    row["properties_schema"]["source_bindings"]
                )
                values["updated_at"] = datetime.now(UTC)
            if (
                isinstance(body, InterfaceDefinition)
                and values["required_fields"] != row["required_fields"]
            ):
                self._require_unused_interface(connection, context, row["code"])
            updated = connection.execute(update(relation).where(
                *scoped(relation, context), relation.c[id_column] == key,
            ).values(**values, version=row["version"] + 1).returning(relation)).mappings().one()
            return definition_view(family, updated)

    def _require_unused_interface(self, connection: Connection, context: TrustedExecutionContext,
                                  code: str) -> None:
        relation = table(connection, "strong_object_type")
        uses_interface = connection.scalar(select(relation.c.object_type_id).where(
            relation.c.environment_id == context.environment_id,
            relation.c.status == "Published", relation.c.implements_interfaces.contains([code]),
        ).limit(1))
        if uses_interface is not None:
            raise OntologyFailure(409, "IMMUTABLE_REVISION", "已被采用的接口字段不可原地修改")

    def delete_interface(self, context: TrustedExecutionContext, key: UUID, expected: str) -> None:
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            row = self._get(connection, context, "interfaces", key, lock=True)
            require_version(expected, row["version"])
            self._require_unused_interface(connection, context, row["code"])
            relation = table(connection, "semantic_interface")
            connection.execute(delete(relation).where(
                *scoped(relation, context), relation.c.interface_id == key,
            ))

    def _validate_properties(self, body: ObjectTypeDefinition | InterfaceDefinition) -> None:
        properties = (
            body.properties if isinstance(body, ObjectTypeDefinition) else body.required_fields
        )
        if len({field.field_name for field in properties}) != len(properties):
            raise OntologyFailure(422, "ONTOLOGY_FIELD_DUPLICATE", "字段名不可重复")
        if isinstance(body, ObjectTypeDefinition) and not any(
            field.is_primary_key for field in properties
        ):
            raise OntologyFailure(422, "ONTOLOGY_PRIMARY_KEY_REQUIRED", "需要定义主键")
        for field in properties:
            if (not field.unit.strip() or
                    (field.data_type.value in {"decimal", "integer"} and field.unit == "-")):
                raise OntologyFailure(422, "ONTOLOGY_UNIT_REQUIRED", "数值属性需要明确单位")
            if (field.data_type.value == "legacy_text" or
                    (field.is_temporal and field.data_type.value not in {"date", "datetime"}) or
                    (field.is_primary_key
                     and field.data_type.value not in {"uuid", "string", "integer"})):
                raise OntologyFailure(
                    422, "ONTOLOGY_PROPERTY_TYPE_INVALID", "属性类型与主键或时态标记不符",
                )

    def _validate_references(self, connection: Connection, context: TrustedExecutionContext,
                             body: Definition, *, publish: bool) -> None:
        if isinstance(body, InterfaceDefinition):
            self._validate_properties(body)
        if isinstance(body, ObjectTypeDefinition) and publish:
            self._validate_properties(body)
            interfaces = table(connection, "semantic_interface")
            fields = {field.field_name: field for field in body.properties}
            for code_ref in body.implements_interfaces:
                required = connection.scalar(select(interfaces.c.required_fields).where(
                    *scoped(interfaces, context), interfaces.c.code == code_ref.root,
                ))
                if required is None or any(
                    item["field_name"] not in fields or any(
                        getattr(fields[item["field_name"]], name) != item[name]
                        for name in ("unit", "is_primary_key", "is_temporal")
                    ) or fields[item["field_name"]].data_type.value != item["data_type"]
                    for item in required
                ):
                    raise OntologyFailure(
                        422, "ONTOLOGY_INTERFACE_MISMATCH", "对象字段不满足已绑定接口",
                    )
        if isinstance(body, (LinkTypeDefinition, ActionTypeDefinition)):
            targets = [body.target_object_type_id]
            if isinstance(body, LinkTypeDefinition):
                targets.append(body.source_object_type_id)
                if body.source_object_type_id == body.target_object_type_id:
                    raise OntologyFailure(
                        422, "ONTOLOGY_LINK_SELF_REFERENCE", "关系两端不可引用同一对象类型",
                    )
            for target in targets:
                row = self._get(connection, context, "types", target)
                if publish and row["status"] != "Published":
                    raise OntologyFailure(
                        422, "ONTOLOGY_DEPENDENCY_UNPUBLISHED", "关联对象类型尚未发布",
                    )
        if isinstance(body, ActionTypeDefinition):
            schema = body.input_schema
            if (not body.requires_approval or schema.get("type") != "object" or
                    schema.get("additionalProperties") is not False or
                    not Draft202012Validator(Draft202012Validator.META_SCHEMA).is_valid(schema)):
                raise OntologyFailure(
                    422, "ONTOLOGY_ACTION_SCHEMA_INVALID", "动作需要原审批与封闭对象参数结构",
                )

    def change_status(self, context: TrustedExecutionContext, family: Family, key: UUID,
                      expected: str, status: Literal["Published", "Disabled"]) -> Definition:
        if family == "interfaces":
            raise OntologyFailure(422, "ONTOLOGY_INTERFACE_STATE", "接口使用独立版本记录")
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            return self._change_status(connection, context, family, key, expected, status)

    def _change_status(self, connection: Connection, context: TrustedExecutionContext,
                       family: Family, key: UUID, expected: str, status: str) -> Definition:
        name, id_column, _ = FAMILIES[family]
        row = self._get(connection, context, family, key, lock=True)
        require_version(expected, row["version"])
        if (status == "Published" and row["status"] != "Draft") or row["status"] == "Disabled":
            raise OntologyFailure(409, "ONTOLOGY_STATE_CONFLICT", "当前修订状态不支持该操作")
        relation = table(connection, name)
        values = {"status": status, "version": row["version"] + 1}
        if status == "Published":
            self._validate_references(
                connection, context, definition_view(family, row), publish=True,
            )
        if family == "types":
            values["updated_at"] = datetime.now(UTC)
            if status == "Published":
                self._propagate_revision(connection, context, relation, row)
            elif row["status"] == "Published":
                self._mark_impact(connection, context, "ONTOLOGY", key, row["revision"])
        updated = connection.execute(update(relation).where(
            *scoped(relation, context), relation.c[id_column] == key,
        ).values(**values).returning(relation)).mappings().one()
        return definition_view(family, updated)

    def _propagate_revision(self, connection: Connection, context: TrustedExecutionContext,
                            relation, current: RowMapping) -> None:
        prior = connection.execute(select(relation).where(
            *scoped(relation, context), relation.c.code == current["code"],
            relation.c.status == "Published",
        )).mappings()
        fields = {
            field["field_name"]: field for field in current["properties_schema"]["properties"]
        }
        for row in prior:
            if any(fields.get(field["field_name"]) != field
                   for field in row["properties_schema"]["properties"]) or not set(
                row["implements_interfaces"]
            ).issubset(current["implements_interfaces"]):
                self._mark_impact(
                    connection, context, "ONTOLOGY", row["object_type_id"], current["revision"],
                )

    def lineage(self, context: TrustedExecutionContext, kind: str | None,
                resource_id: UUID | None) -> list[LineageEdge]:
        with transaction(self.engine, context) as connection:
            if kind is not None and resource_id is not None:
                return [edge_view(row) for row in reachable(connection, kind, resource_id)]
            relation = table(connection, "lineage_edge")
            return [edge_view(row) for row in connection.execute(select(relation).where(
                *scoped(relation, context),
            ).order_by(relation.c.upstream_kind, relation.c.upstream_id)).mappings()]

    def add_edge(self, context: TrustedExecutionContext, edge: LineageEdge) -> LineageEdge:
        check_scope(context, edge.environment_id, edge.organization_id)
        if not all(1 <= len(revision.strip()) <= 64 for revision in (
            edge.upstream_revision, edge.downstream_revision,
        )):
            raise OntologyFailure(422, "ONTOLOGY_REVISION_INVALID", "血缘修订长度无效")
        upstream = (edge.upstream_kind.value, edge.upstream_id)
        downstream = (edge.downstream_kind.value, edge.downstream_id)
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            if upstream == downstream or any(
                (row["downstream_kind"], row["downstream_id"]) == upstream
                for row in reachable(connection, *downstream)
            ):
                raise OntologyFailure(409, "ONTOLOGY_LINEAGE_CYCLE", "血缘关系存在有向环")
            relation = table(connection, "lineage_edge")
            state = edge.revalidation_state.value
            if release_blocked(connection, context, *upstream):
                state = "REVALIDATION_REQUIRED"
            values = edge.model_dump(mode="json") | {
                "revalidation_state": state,
                "blocked_at": datetime.now(UTC) if state == "REVALIDATION_REQUIRED" else None,
            }
            row = connection.execute(insert(relation).values(**values).on_conflict_do_nothing()
                                     .returning(relation)).mappings().one_or_none()
            if row is None:
                raise OntologyFailure(409, "ONTOLOGY_LINEAGE_EXISTS", "血缘关系已存在")
            return edge_view(row)

    def _mark_impact(self, connection: Connection, context: TrustedExecutionContext,
                     kind: str, resource_id: UUID, revision: str) -> list[LineageEdge]:
        mark_dependency_revalidation(connection, context, kind, resource_id)
        relation = table(connection, "lineage_edge")
        connection.execute(update(relation).where(
            *scoped(relation, context), relation.c.upstream_kind == kind,
            relation.c.upstream_id == resource_id,
        ).values(upstream_revision=revision))
        return [edge_view(row) for row in reachable(connection, kind, resource_id)]

    def impact(self, context: TrustedExecutionContext, kind: str, resource_id: UUID,
               revision: str) -> list[LineageEdge]:
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            return self._mark_impact(connection, context, kind, resource_id, revision)

    def revalidate_application(
        self, context: TrustedExecutionContext, edge_id: UUID, upstream_revision: str,
        downstream_revision: str, evaluation_id: UUID,
    ) -> LineageEdge:
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            edges = table(connection, "lineage_edge")
            condition = (*scoped(edges, context), edges.c.edge_id == edge_id)
            edge = connection.execute(select(edges).where(*condition)
                                      .with_for_update()).mappings().one_or_none()
            if edge is None:
                raise OntologyFailure(404, "ONTOLOGY_LINEAGE_UNAVAILABLE", "当前范围没有该血缘关系")
            if edge["revalidation_evaluation_id"] == evaluation_id and (
                edge["upstream_revision"], edge["downstream_revision"]
            ) == (upstream_revision, downstream_revision):
                return edge_view(edge)
            if (
                edge["downstream_kind"] != "APPLICATION"
                or edge["revalidation_state"] != "REVALIDATION_REQUIRED"
                or edge["upstream_revision"] != upstream_revision
            ):
                raise OntologyFailure(
                    409, "ONTOLOGY_REVALIDATION_CHANGED", "血缘复验对象或修订已变化",
                )
            proof = connection.execute(text("""
                SELECT result.report, evaluation.dependency_snapshot AS dependencies
                FROM quality.evaluation evaluation
                JOIN quality.evaluation_result result
                    USING (environment_id,organization_id,evaluation_id)
                WHERE (environment_id,organization_id,evaluation_id) =
                    (:environment,:organization,:evaluation)
            """), {
                "environment": context.environment_id, "organization": context.organization_id,
                "evaluation": evaluation_id,
            }).one_or_none()
            if proof is None:
                raise OntologyFailure(
                    422, "ONTOLOGY_REVALIDATION_PROOF_REQUIRED", "没有可用的评估回执",
                )
            report = EvaluationExecutionReport.model_validate(proof.report)
            if (
                proof.dependencies.get("application_id") != str(edge["downstream_id"])
                or proof.dependencies.get("revision") != downstream_revision
                or report.verdict.value != "Passed"
                or report.completed_at <= edge["blocked_at"]
                or any(sample.state.value != "Passed" for sample in report.samples)
            ):
                raise OntologyFailure(422, "ONTOLOGY_REVALIDATION_PROOF_INVALID",
                                      "复验需要变更后的同一应用修订及通过的完整评估")
            updated = connection.execute(update(edges).where(*condition).values(
                downstream_revision=downstream_revision, revalidation_state="VALID",
                revalidation_evaluation_id=evaluation_id,
            ).returning(edges)).mappings().one()
            return edge_view(updated)

    def import_pack(self, context: TrustedExecutionContext, pack: OntologyPack,
                    sources: dict[str, UUID]) -> list[Definition]:
        aliases = {
            field.source_column.partition(".")[0]
            for body in [*pack.object_types, *pack.interfaces]
            for field in (
                body.properties if isinstance(body, ObjectTypeDefinition) else body.required_fields
            )
        }
        if aliases - sources.keys():
            raise OntologyFailure(422, "SOURCE_MAPPING_MISSING", "导入需要完整的目标环境数据源映射")
        unsigned = pack.model_dump(mode="json", exclude={"package_digest"})
        if pack_digest(unsigned) != pack.package_digest:
            raise OntologyFailure(422, "ONTOLOGY_PACK_DIGEST_INVALID", "本体包摘要校验失败")
        bindings = {alias: str(sources[alias]) for alias in aliases}
        identities = {body.object_type_id: uuid4() for body in pack.object_types}
        if len(identities) != len(pack.object_types) or any(
            target not in identities for target in (
                *(link.source_object_type_id for link in pack.link_types),
                *(link.target_object_type_id for link in pack.link_types),
                *(action.target_object_type_id for action in pack.action_types),
            )
        ):
            raise OntologyFailure(
                422, "ONTOLOGY_PACK_REFERENCE_INVALID", "本体包对象引用不完整或重复",
            )
        scope = {
            "environment_id": context.environment_id, "organization_id": context.organization_id,
        }
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            import_table = table(connection, "ontology_pack_import")
            prior = connection.execute(select(import_table).where(
                *scoped(import_table, context), import_table.c.pack_id == pack.pack_id,
                import_table.c.package_version == pack.version,
            )).mappings().one_or_none()
            if prior is not None:
                if (
                    prior["package_digest"] != pack.package_digest
                    or prior["source_mapping"] != bindings
                ):
                    raise OntologyFailure(
                        409, "ONTOLOGY_PACK_CONFLICT", "本体包版本已使用其他配置导入",
                    )
                return [definition_view(family, self._get(connection, context, family, UUID(key)))
                        for family, key in prior["definition_refs"]]
            for source in set(bindings.values()):
                permitted = connection.scalar(text("""
                    SELECT EXISTS (SELECT 1 FROM data.source_connection
                    WHERE environment_id = :environment AND organization_id = :organization
                      AND resource_id = :source
                      AND status = 'NORMAL' AND validation_state = 'PASSED')
                """), {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id), "source": UUID(source),
                })
                if not permitted:
                    raise OntologyFailure(
                        422, "SOURCE_MAPPING_MISSING", "目标数据源无效或尚未通过校验",
                    )
            imported = []
            references: list[tuple[Family, str]] = []
            for interface in pack.interfaces:
                key = uuid4()
                definition = interface.model_copy(update={
                    "environment_id": context.environment_id, "interface_id": key, "version": "1",
                })
                imported.append(self._insert(connection, context, "interfaces", definition))
                references.append(("interfaces", str(key)))
            for body in pack.object_types:
                draft = ObjectTypeDefinition.model_validate(body.model_dump(mode="json") | scope | {
                    "object_type_id": identities[body.object_type_id],
                    "version": "1", "status": "Draft",
                })
                self._insert(connection, context, "types", draft, bindings)
                imported.append(self._change_status(
                    connection, context, "types", draft.object_type_id, '"1"', "Published",
                ))
                references.append(("types", str(draft.object_type_id)))
            for family, entries in (
                ("links", pack.link_types), ("action-types", pack.action_types),
            ):
                _, id_column, model = FAMILIES[family]
                for body in entries:
                    key = uuid4()
                    values = body.model_dump(mode="json") | scope | {
                        id_column: key,
                        "target_object_type_id": identities[body.target_object_type_id],
                        "version": "1", "status": "Draft",
                    }
                    if isinstance(body, LinkTypeDefinition):
                        values["source_object_type_id"] = identities[body.source_object_type_id]
                    self._insert(connection, context, family, model.model_validate(values))
                    imported.append(self._change_status(
                        connection, context, family, key, '"1"', "Published",
                    ))
                    references.append((family, str(key)))
            connection.execute(import_table.insert().values(
                **scope, import_id=uuid4(), pack_id=pack.pack_id, package_version=pack.version,
                package_digest=pack.package_digest, source_mapping=bindings,
                definition_refs=references, imported_by=context.executor_id,
            ))
            return imported


def marking_view(row: RowMapping) -> SecurityMarkingRule:
    return SecurityMarkingRule.model_validate(dict(row) | {"version": str(row["version"])})
