import hashlib
from collections.abc import Callable, Sequence
from uuid import UUID

import rfc8785
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.asset_models import ArtifactSourceBinding
from senly.contracts.core_models import ControlledResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import ResultStore, RunScope, set_scope

from .errors import AssetFailure

type ResultAuthority = Callable[[Connection, TrustedExecutionContext, RunScope, UUID, str], None]
type SourceAuthority = Callable[
    [Connection, TrustedExecutionContext, RunScope, ControlledResult], None
]


class ArtifactSourceResolver:
    def __init__(
        self,
        results: ResultStore,
        result_authority: ResultAuthority,
        source_authority: SourceAuthority,
    ) -> None:
        self.results = results
        self.result_authority = result_authority
        self.source_authority = source_authority

    def resolve(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        source_run_id: UUID,
        result_refs: Sequence[UUID],
    ) -> list[ArtifactSourceBinding]:
        if not connection.in_transaction():
            raise ValueError("成果来源解析需要调用方当前事务")
        if len(set(result_refs)) != len(result_refs):
            raise AssetFailure(422, "INVALID_ARTIFACT_SOURCE", "成果来源引用存在重复")
        scope = RunScope(context.environment_id, context.organization_id, source_run_id)
        set_scope(connection, scope)
        self.result_authority(connection, context, scope, source_run_id, "run")
        original_run = connection.scalar(
            text(
                "SELECT run_id FROM runtime.run WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id"
            ),
            scope.parameters(),
        )
        if original_run is None:
            raise AssetFailure(404, "ARTIFACT_SOURCE_UNAVAILABLE", "当前范围没有对应的原Run")
        bindings: list[ArtifactSourceBinding] = []
        for result_ref in result_refs:
            metadata = (
                connection.execute(
                    text(
                        "SELECT object_id,resource_type FROM runtime.result "
                        "WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id "
                        "AND result_ref=:result_ref"
                    ),
                    {**scope.parameters(), "result_ref": result_ref},
                )
                .mappings()
                .one_or_none()
            )
            if metadata is None:
                raise AssetFailure(
                    404, "ARTIFACT_SOURCE_UNAVAILABLE", "原Run没有对应的固定成果来源"
                )
            self.result_authority(
                connection, context, scope, metadata["object_id"], metadata["resource_type"]
            )
            result = self.results.read(connection, scope, result_ref)
            self.source_authority(connection, context, scope, result)
            bindings.append(
                ArtifactSourceBinding(
                    result_ref=result_ref,
                    schema_id=result.schema_id,
                    schema_version=result.schema_version,
                    content_checksum=hashlib.sha256(rfc8785.dumps(result.content)).hexdigest(),
                )
            )
        return bindings

    def verify(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        source_run_id: UUID,
        result_refs: Sequence[UUID],
        expected: Sequence[ArtifactSourceBinding],
    ) -> None:
        current = self.resolve(connection, context, source_run_id, result_refs)
        if list(expected) != current:
            raise AssetFailure(
                409, "ARTIFACT_SOURCE_CHANGED", "成果来源与固定Schema或内容摘要不一致"
            )
