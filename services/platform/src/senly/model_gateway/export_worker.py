from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService

if TYPE_CHECKING:
    from .registry import ModelRegistry

EXPORT_QUEUE = "SIMULATED-model-export"
EXPORT_NODE_KEY = "model-export"
EXPORT_INPUT_SCHEMA_REF = "urn:senly:simulation:model-export-input:1.0.0"
EXPORT_RESULT_SCHEMA_REF = "urn:senly:lld:model-export:1.0.0#/$defs/ModelDirectoryExportResult"
EXPORT_RESULT_SCHEMA_VERSION = "1.0.0"
EXPORT_COMPLETION_RULE = "SIMULATED-model-export-completion-v1"
EXPORT_INPUT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": EXPORT_INPUT_SCHEMA_REF,
    "type": "object",
    "required": ["export_id"],
    "properties": {"export_id": {"type": "string", "format": "uuid"}},
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ExportAuthority:
    export_id: UUID
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    purpose: str
    scope_version: int
    model_ids: list[UUID]


type WorkerRevalidate = Callable[[Connection, ExportAuthority], list[UUID]]


def export_checksum(content: dict[str, Any]) -> str:
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SimulatedExportManifestProvider(SimulatedManifestProvider):
    def __init__(self, admissions: dict[UUID, Admission], results: ResultStore) -> None:
        super().__init__(admissions)
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission:
        if not connection.in_transaction():
            raise ValueError("模拟目录导出需要调用方当前事务")
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前模拟导出发布不可用")
        if context.action != "model.export":
            raise PermissionError("当前主体没有目录导出授权")
        if request.input.resource_ids or request.context_grant_id is not None:
            raise PermissionError("目录导出不接受内容资源")
        if request.input.source_event_id is not None:
            raise PermissionError("目录导出不能声明触发器事件")
        if context.purpose != request.purpose:
            raise PermissionError("当前授权用途与任务用途不一致")
        admission.document()
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != EXPORT_COMPLETION_RULE:
            return False
        row = (
            connection.execute(
                text(
                    "SELECT j.export_id,j.result_ref,j.checksum,b.step_id,j.run_id,"
                    "st.status AS step_status,b.step_id AS binding_step "
                    "FROM model_gateway.export_job j "
                    "JOIN model_gateway.export_binding b USING(environment_id,organization_id,"
                    "export_id) "
                    "JOIN runtime.step st ON st.environment_id=j.environment_id "
                    "AND st.organization_id=j.organization_id AND st.run_id=j.run_id "
                    "AND st.step_id=b.step_id "
                    "WHERE j.environment_id=:environment_id "
                    "AND j.organization_id=:organization_id AND j.run_id=:run_id "
                    "AND j.state='Ready' AND j.result_ref IS NOT NULL"
                ),
                scope.parameters(),
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["step_status"] != "Succeeded":
            return False
        if row["binding_step"] != row["step_id"]:
            return False
        result = self.results.read(connection, scope, row["result_ref"])
        if (
            str(result.schema_id) != EXPORT_RESULT_SCHEMA_REF
            or result.schema_version != EXPORT_RESULT_SCHEMA_VERSION
        ):
            return False
        content = cast(dict[str, Any], result.content)
        if export_checksum(content) != row["checksum"]:
            return False
        return (
            content["export_id"] == str(row["export_id"])
            and content["run_id"] == str(row["run_id"])
            and content["step_id"] == str(row["step_id"])
        )


def simulated_export_manifest(
    application_id: UUID, manifest_id: UUID, results: ResultStore
) -> SimulatedExportManifestProvider:
    admission = Admission(
        application_id=application_id,
        manifest_id=manifest_id,
        input_schema_ref=EXPORT_INPUT_SCHEMA_REF,
        completion_rule_ref=EXPORT_COMPLETION_RULE,
        nodes=(NodeDefinition(EXPORT_NODE_KEY, queue=EXPORT_QUEUE),),
        business_state=BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED目录导出没有源交易",
        ),
    )
    return SimulatedExportManifestProvider({manifest_id: admission}, results)


class ModelExportWorker:
    def __init__(
        self,
        engine: Engine,
        runs: RunService,
        results: ResultStore,
        registry: ModelRegistry,
        revalidate: WorkerRevalidate,
        *,
        queue: str = EXPORT_QUEUE,
        node_key: str = EXPORT_NODE_KEY,
        lease_seconds: int = 60,
    ) -> None:
        if runs.engine is not engine:
            raise ValueError("导出Worker与RunService必须使用同一数据库连接引擎")
        self.engine = engine
        self.runs = runs
        self.results = results
        self.registry = registry
        self.revalidate = revalidate
        self.queue = queue
        self.node_key = node_key
        self.lease_seconds = lease_seconds

    def _pending(self, environment_id: UUID, organization_id: UUID) -> RowMapping | None:
        with self.engine.begin() as reader:
            reader.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {"environment": str(environment_id), "organization": str(organization_id)},
            )
            return (
                reader.execute(
                    text(
                        "SELECT j.export_id,j.run_id,j.job_id,j.principal_id,j.purpose,j.filters,"
                        "j.models,j.scope_snapshot_ref,b.step_id,s.as_of,s.sequence,"
                        "s.scope_version,r.status "
                        "FROM model_gateway.export_job j "
                        "JOIN model_gateway.export_binding b USING(environment_id,organization_id,"
                        "export_id) "
                        "JOIN model_gateway.directory_snapshot s "
                        "ON s.environment_id=j.environment_id "
                        "AND s.organization_id=j.organization_id "
                        "AND s.snapshot_id=j.scope_snapshot_ref "
                        "JOIN runtime.run r ON r.environment_id=j.environment_id "
                        "AND r.organization_id=j.organization_id AND r.run_id=b.run_id "
                        "WHERE j.environment_id=:environment AND j.organization_id=:organization "
                        "AND j.state='Pending' ORDER BY j.created_at,j.export_id LIMIT 1"
                    ),
                    {"environment": environment_id, "organization": organization_id},
                )
                .mappings()
                .one_or_none()
            )

    def _mark_unknown(self, environment_id: UUID, organization_id: UUID, export_id: UUID) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {"environment": str(environment_id), "organization": str(organization_id)},
            )
            connection.execute(
                text(
                    "UPDATE model_gateway.export_job SET state='Unknown' "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND export_id=:export AND state='Pending'"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "export": export_id,
                },
            )

    def run_once(self, environment_id: UUID, organization_id: UUID, owner: UUID) -> bool:
        pending = self._pending(environment_id, organization_id)
        if pending is None:
            return False
        if pending["status"] in {"Cancelled", "Failed"}:
            self._mark_unknown(environment_id, organization_id, pending["export_id"])
            return True
        scope = RunScope(environment_id, organization_id, pending["run_id"])
        lease = self.runs.claim_step(scope, self.queue, owner, self.lease_seconds)
        if lease is None:
            return False
        recorded = cast(list[dict[str, Any]] | None, pending["models"])
        scope_version = cast(int | None, pending["scope_version"])
        if recorded is None or scope_version is None:
            self._mark_unknown(environment_id, organization_id, pending["export_id"])
            return True
        model_ids = [UUID(str(item["model_id"])) for item in recorded]
        authority = ExportAuthority(
            export_id=pending["export_id"],
            environment_id=environment_id,
            organization_id=organization_id,
            principal_id=pending["principal_id"],
            purpose=pending["purpose"],
            scope_version=int(pending["scope_version"]),
            model_ids=model_ids,
        )
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, environment_id, organization_id)
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            if set(self.revalidate(connection, authority)) != set(model_ids):
                raise PermissionError("目录导出的当前授权已经变化，不能发布结果")
            content = self.registry.build_export_document(
                connection,
                environment_id,
                organization_id,
                export_id=pending["export_id"],
                snapshot_id=pending["scope_snapshot_ref"],
                run_id=pending["run_id"],
                step_id=pending["step_id"],
                job_id=pending["job_id"],
                scope_version=int(pending["scope_version"]),
                filters=pending["filters"],
                purpose=pending["purpose"],
                as_of=pending["as_of"],
                watermark=pending["sequence"],
                visible_ids=model_ids,
            )
            checksum = self.registry.checksum(content)
            result_ref = uuid4()
            self.results.save(
                connection,
                scope,
                result_ref=result_ref,
                resource_type="step_output",
                object_id=pending["step_id"],
                version=1,
                schema_id=EXPORT_RESULT_SCHEMA_REF,
                schema_version=EXPORT_RESULT_SCHEMA_VERSION,
                content=content,
            )
            connection.execute(
                text(
                    "UPDATE model_gateway.export_job SET state='Ready',result_ref=:result,"
                    "checksum=:checksum WHERE environment_id=:environment "
                    "AND organization_id=:organization AND export_id=:export AND state='Pending'"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "export": pending["export_id"],
                    "result": str(result_ref),
                    "checksum": checksum,
                },
            )
            self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
        return True
