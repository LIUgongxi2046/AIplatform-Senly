from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import MetaData, Table, func, text, update
from sqlalchemy.engine import Connection, Engine

from senly.identity.models import TrustedExecutionContext


@contextmanager
def transaction(engine: Engine, context: TrustedExecutionContext) -> Iterator[Connection]:
    with engine.begin() as connection:
        connection.execute(text("""
            SELECT set_config('senly.environment_id', :environment, true),
                   set_config('senly.organization_id', :organization, true)
        """), {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        })
        yield connection


def lock_graph(connection: Connection, context: TrustedExecutionContext) -> None:
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"), {
        "scope": f"ontology:{context.environment_id}:{context.organization_id}",
    })


def release_blocked(connection: Connection, context: TrustedExecutionContext,
                    kind: str, resource_id: UUID) -> bool:
    return bool(connection.scalar(text("""
        SELECT EXISTS (
            SELECT 1 FROM ontology.lineage_edge
             WHERE environment_id = :environment AND organization_id = :organization
               AND downstream_kind = :kind AND downstream_id = :resource
               AND revalidation_state = 'REVALIDATION_REQUIRED'
        )
    """), {
        "environment": context.environment_id, "organization": context.organization_id,
        "kind": kind, "resource": resource_id,
    }))


def table(connection: Connection, name: str) -> Table:
    metadata = connection.info.get("senly_ontology_metadata")
    if metadata is None:
        metadata = MetaData(schema="ontology")
        connection.info["senly_ontology_metadata"] = metadata
    return Table(name, metadata, autoload_with=connection, resolve_fks=False)


def scoped(relation: Table, context: TrustedExecutionContext):
    conditions = [relation.c.environment_id == context.environment_id]
    if "organization_id" in relation.c:
        conditions.append(relation.c.organization_id == context.organization_id)
    return conditions


def reachable(connection: Connection, start_kind: str, start_id: UUID):
    return connection.execute(text("""
        WITH RECURSIVE visited(kind, id) AS (
            SELECT CAST(:kind AS varchar(24)), CAST(:id AS uuid)
            UNION
            SELECT edge.downstream_kind, edge.downstream_id
            FROM ontology.lineage_edge edge
            JOIN visited ON edge.upstream_kind = visited.kind AND edge.upstream_id = visited.id
            WHERE edge.environment_id = current_setting('senly.environment_id')::uuid
              AND edge.organization_id = current_setting('senly.organization_id')::uuid
        )
        SELECT edge.* FROM ontology.lineage_edge edge
        JOIN visited ON edge.upstream_kind = visited.kind AND edge.upstream_id = visited.id
        WHERE edge.environment_id = current_setting('senly.environment_id')::uuid
          AND edge.organization_id = current_setting('senly.organization_id')::uuid
        ORDER BY edge.upstream_kind, edge.upstream_id, edge.downstream_kind, edge.downstream_id
    """), {"kind": start_kind, "id": start_id}).mappings().all()


def mark_dependency_revalidation(connection: Connection, context: TrustedExecutionContext,
                                 kind: str, resource_id: UUID) -> None:
    lock_graph(connection, context)
    ids = [row["edge_id"] for row in reachable(connection, kind, resource_id)]
    if ids:
        relation = table(connection, "lineage_edge")
        connection.execute(update(relation).where(
            *scoped(relation, context), relation.c.edge_id.in_(ids),
        ).values(revalidation_state="REVALIDATION_REQUIRED", blocked_at=func.now(),
                 revalidation_evaluation_id=None))
