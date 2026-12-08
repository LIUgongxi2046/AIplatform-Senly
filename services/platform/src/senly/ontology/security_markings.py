from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_upgrade_models import (
    ObjectTypeDefinition,
    SecurityMarkingRule,
    SecuritySimulationRequest,
    SecuritySimulationResult,
)
from senly.identity.models import TrustedExecutionContext
from senly.ontology.governance import (
    OntologyGovernance,
    check_scope,
    definition_view,
    marking_view,
    require_version,
)
from senly.ontology.governance_store import lock_graph, scoped, table, transaction
from senly.ontology.service import OntologyFailure


def allows(markings: Collection[SecurityMarkingRule], target_scope: str,
           target_ref: str, roles: Collection[str]) -> bool:
    return all(roles and any(role.root in roles for role in rule.allowed_roles)
               for rule in markings if rule.target_scope.value == target_scope
               and rule.target_ref == target_ref)


def security_denied() -> OntologyFailure:
    return OntologyFailure(403, "ONTOLOGY_SCOPE_DENIED", "当前身份无权读取目标对象或关系")


def property_projection(definition: ObjectTypeDefinition, markings: Collection[SecurityMarkingRule],
                        roles: Collection[str]) -> tuple[list[str], list[str]]:
    if not all(allows(markings, "OBJECT", ref, roles)
               for ref in (definition.code, str(definition.object_type_id))):
        raise security_denied()
    visible, redacted = [], []
    for field in definition.properties:
        refs = [f"{ref}.{field.field_name}" for ref in (definition.code, definition.object_type_id)]
        matching = [rule for rule in markings if rule.target_scope.value == "PROPERTY"
                    and rule.target_ref in refs]
        if not matching and field.sensitivity_level.value != "PUBLIC":
            redacted.append(field.field_name)
        elif all(allows(markings, "PROPERTY", ref, roles) for ref in refs):
            visible.append(field.field_name)
        elif any(rule.deny_policy.value == "DENY_403_TRUNCATE" for rule in matching):
            raise security_denied()
        else:
            redacted.append(field.field_name)
    return visible, redacted


class SecurityMarkings:
    def __init__(self, engine: Engine, governance: OntologyGovernance) -> None:
        self.engine = engine
        self.governance = governance

    def list_rules(self, context: TrustedExecutionContext) -> list[SecurityMarkingRule]:
        with transaction(self.engine, context) as connection:
            return self.read_rules(connection, context)

    @staticmethod
    def read_rules(
        connection: Connection, context: TrustedExecutionContext,
    ) -> list[SecurityMarkingRule]:
        relation = table(connection, "security_marking")
        return [marking_view(row) for row in connection.execute(select(relation).where(
            *scoped(relation, context),
        ).order_by(relation.c.target_scope, relation.c.target_ref)).mappings()]

    def save(self, context: TrustedExecutionContext, rule: SecurityMarkingRule,
             expected: str | None, key: UUID | None = None) -> SecurityMarkingRule:
        check_scope(context, rule.environment_id, rule.organization_id)
        if (len(rule.target_ref) > 256 or
                (rule.target_scope.value != "PROPERTY"
                 and rule.deny_policy.value != "DENY_403_TRUNCATE")):
            raise OntologyFailure(
                422, "ONTOLOGY_MARKING_INVALID", "安全标记的目标或拒绝处理方式无效",
            )
        with transaction(self.engine, context) as connection:
            lock_graph(connection, context)
            relation = table(connection, "security_marking")
            values = rule.model_dump(mode="json", exclude={"version"})
            if key is None:
                row = connection.execute(insert(relation).values(**values).on_conflict_do_nothing()
                                         .returning(relation)).mappings().one_or_none()
                if row is None:
                    raise OntologyFailure(409, "ONTOLOGY_MARKING_EXISTS", "安全标记已存在")
                return marking_view(row)
            if key != rule.marking_id:
                raise OntologyFailure(422, "ONTOLOGY_MARKING_INVALID", "安全标记标识不一致")
            conditions = [*scoped(relation, context), relation.c.marking_id == key]
            current = connection.execute(
                select(relation).where(*conditions).with_for_update(),
            ).mappings().one_or_none()
            if current is None:
                raise OntologyFailure(404, "ONTOLOGY_MARKING_NOT_FOUND", "安全标记不存在")
            require_version(expected or "", current["version"])
            if any(values[name] != current[name] for name in ("target_ref", "target_scope")):
                raise OntologyFailure(422, "ONTOLOGY_MARKING_INVALID", "安全标记的目标不可原地修改")
            row = connection.execute(update(relation).where(*conditions).values(
                allowed_roles=values["allowed_roles"], deny_policy=values["deny_policy"],
                version=current["version"] + 1,
            ).returning(relation)).mappings().one()
            return marking_view(row)

    def simulate(self, context: TrustedExecutionContext,
                 request: SecuritySimulationRequest) -> SecuritySimulationResult:
        with transaction(self.engine, context) as connection:
            row = self.governance._get(connection, context, "types", request.object_type_id)
            definition = ObjectTypeDefinition.model_validate(
                definition_view("types", row).model_dump(),
            )
            markings = self.read_rules(connection, context)
            roles = {request.persona_code}
            visible, redacted = property_projection(definition, markings, roles)
            links = table(connection, "strong_link_type")
            linked = connection.execute(select(links.c.link_type_id, links.c.code).where(
                *scoped(links, context),
                (links.c.source_object_type_id == request.object_type_id) |
                (links.c.target_object_type_id == request.object_type_id),
            )).all()
            refs = {definition.code, str(definition.object_type_id)}
            refs.update(ref for key, code in linked for ref in (str(key), code))
            cross_allowed = all(allows(markings, "LINK", ref, roles) for ref in refs)
            return SecuritySimulationResult(
                persona_code=request.persona_code, object_type_id=request.object_type_id,
                visible_fields=visible, redacted_fields=redacted, cross_link_allowed=cross_allowed,
                denial_code=None if cross_allowed else "ONTOLOGY_SCOPE_DENIED",
            )
