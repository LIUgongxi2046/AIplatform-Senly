from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict, cast
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.capability_models import (
    CapabilityEnableInput,
    CapabilityVerificationResult,
    Mode,
    ModelActiveConfiguration,
    ModelConfiguration,
    ModelCreateInput,
    ModelDirectoryExportInput,
    ModelDisableInput,
    ModelExitPlan,
    ModelPatchInput,
    ModelStatus,
    ModelVerificationReviewView,
    ModelView,
    Status,
    VerificationState,
)
from senly.contracts.governance_models import (
    EvidenceRef,
    GovernanceExportResult,
    IntegrityState,
    Outcome,
    State,
)
from senly.contracts.metering_models import ModelCallConfiguration
from senly.contracts.models import CreateRunRequest, RunInput3
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import (
    ModelCommandConflict,
    ModelInputError,
    ModelScopeVersionConflict,
    ModelUnavailable,
    ModelVersionConflict,
)
from senly.model_gateway.export_authority import (
    ExportAuthentication,
    ExportAuthorization,
    ExportModelBinding,
    ModelExportAuthorityStore,
)
from senly.model_gateway.export_worker import export_checksum
from senly.model_gateway.provider import ProviderReply
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService


class ModelListEntry(TypedDict):
    model_id: UUID
    created_at: datetime
    document: dict[str, Any]


class ModelSnapshot(TypedDict):
    snapshot_id: UUID | None
    sequence: int
    as_of: datetime


type ScopeGuard = Callable[[Connection, list[UUID], str], list[UUID]]

EXPORT_RESULT_SCHEMA_REF = "urn:senly:lld:model-export:1.0.0#/$defs/ModelDirectoryExportResult"
EXPORT_RESULT_VERSION = "1.0.0"


def validate_model_patch_input(request: ModelPatchInput) -> None:
    updates = request.model_dump(exclude_unset=True)
    if not updates or any(value is None for value in updates.values()):
        raise ModelInputError("模型更新需要有效字段，字段不能清空")


def directory_filters(filters: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in filters.items() if value is not None}


class ModelRegistry:
    def __init__(
        self,
        engine: Engine,
        runs: RunService | None = None,
        *,
        export_application_id: UUID | None = None,
        export_manifest_id: UUID | None = None,
        export_queue: str = "model-export",
        export_node_key: str = "model-export",
        export_run_lifetime_seconds: int = 900,
        results: ResultStore | None = None,
        audit: AuditStore | None = None,
    ) -> None:
        self.engine = engine
        self.runs = runs
        self.export_application_id = export_application_id
        self.export_manifest_id = export_manifest_id
        self.export_queue = export_queue
        self.export_node_key = export_node_key
        self.export_run_lifetime_seconds = export_run_lifetime_seconds
        self.results = results
        self.audit = audit

    def set_scope(
        self, connection: Connection, environment_id: UUID, organization_id: UUID
    ) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(environment_id), "organization": str(organization_id)},
        )

    def current(
        self, connection: Connection, environment_id: UUID, organization_id: UUID, model_id: UUID
    ) -> ModelView:
        self.set_scope(connection, environment_id, organization_id)
        document = connection.execute(
            text(
                "SELECT document FROM model_gateway.model_resource "
                "WHERE environment_id=:environment "
                "AND organization_id=:organization AND model_id=:model FOR UPDATE"
            ),
            {"environment": environment_id, "organization": organization_id, "model": model_id},
        ).scalar_one_or_none()
        if document is None:
            raise ModelUnavailable("当前范围没有对应模型")
        return ModelView.model_validate(document)

    def _authorize(self, context: TrustedExecutionContext, model_id: UUID, action: str) -> None:
        if context.resource_id != model_id or context.action != action:
            raise PermissionError("当前授权与模型对象或操作不一致")

    def list_ids(
        self,
        context: TrustedExecutionContext,
        visible_ids: list[UUID],
        owner_id: UUID | None,
        status: ModelStatus | None,
        watermark: int,
        before_created: datetime | None,
        before_id: UUID | None,
        limit: int,
        search: str | None = None,
        guard: ScopeGuard | None = None,
    ) -> list[ModelListEntry]:
        if context.action != "model.read":
            raise PermissionError("当前授权不包含模型读取权限")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            if guard is not None:
                visible_ids = guard(connection, visible_ids, context.action)
                if not visible_ids:
                    return []
            rows = self._documents(
                connection,
                context.environment_id,
                context.organization_id,
                visible_ids,
                watermark,
                {"owner_id": owner_id, "status": status, "search": search},
                before_created,
                before_id,
                limit + 1,
            )
            return [
                ModelListEntry(
                    model_id=row["model_id"], created_at=row["created_at"], document=row["document"]
                )
                for row in rows
            ]

    def _documents(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        visible_ids: list[UUID],
        watermark: int,
        filters: dict[str, Any],
        before_created: datetime | None,
        before_id: UUID | None,
        limit: int | None,
    ) -> list[dict[str, Any]]:
        owner_id = filters.get("owner_id")
        status = filters.get("status")
        search = filters.get("search")
        rows = (
            connection.execute(
                text(
                    "SELECT model_id,sequence,document,source,"
                    "CAST(document->>'created_at' AS timestamptz) AS created_at FROM ("
                    "SELECT DISTINCT ON (model_id) model_id,sequence,document,source "
                    "FROM model_gateway.directory_version "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND sequence<=:watermark AND model_id=ANY(:visible_ids) "
                    "ORDER BY model_id,sequence DESC) current_version "
                    "WHERE (CAST(:owner AS uuid) IS NULL OR "
                    "document->>'owner_id'=CAST(:owner AS text)) "
                    "AND (CAST(:status AS text) IS NULL OR document->>'status'=:status) "
                    "AND (CAST(:search AS text) IS NULL OR "
                    "position(lower(:search) in lower(document->>'name'))>0 OR "
                    "position(lower(:search) in "
                    "lower(document->'definition'->>'provider'))>0 OR "
                    "position(lower(:search) in "
                    "lower(document->'definition'->>'model_version'))>0 "
                    "OR position(lower(:search) in lower(model_id::text))>0) "
                    "AND (CAST(:before_created AS timestamptz) IS NULL OR "
                    "(CAST(document->>'created_at' AS timestamptz),model_id)"
                    "<(:before_created,:before_id)) "
                    "ORDER BY CAST(document->>'created_at' AS timestamptz) DESC,model_id DESC "
                    "LIMIT :limit"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "visible_ids": visible_ids,
                    "owner": owner_id,
                    "status": status.value if isinstance(status, ModelStatus) else status,
                    "search": search,
                    "watermark": watermark,
                    "before_created": before_created,
                    "before_id": before_id,
                    "limit": limit,
                },
            )
            .mappings()
            .all()
        )
        return [dict(row) for row in rows]

    def read_head(
        self,
        context: TrustedExecutionContext,
        filters: dict[str, Any],
        purpose: str,
        guard: ScopeGuard | None = None,
    ) -> ModelSnapshot:
        if context.action != "model.read":
            raise PermissionError("当前授权不包含模型读取权限")
        with self.engine.connect() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            if guard is not None:
                guard(connection, [], context.action)
            row = (
                connection.execute(
                    text(
                        "SELECT sequence,committed_at FROM model_gateway.directory_commit "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "ORDER BY sequence DESC LIMIT 1"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return ModelSnapshot(snapshot_id=None, sequence=0, as_of=datetime.now(UTC))
        return ModelSnapshot(snapshot_id=None, sequence=row["sequence"], as_of=row["committed_at"])

    def snapshot(self, context: TrustedExecutionContext, as_of: datetime) -> ModelSnapshot | None:
        with self.engine.connect() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            row = (
                connection.execute(
                    text(
                        "SELECT sequence,committed_at FROM model_gateway.directory_commit "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND committed_at=:as_of"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "as_of": as_of,
                    },
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        return ModelSnapshot(snapshot_id=None, sequence=row["sequence"], as_of=row["committed_at"])

    def _record_version(self, connection: Connection, view: ModelView, source: str) -> None:
        sequence = connection.execute(
            text(
                "INSERT INTO model_gateway.directory_sequence(environment_id,organization_id,"
                "sequence) VALUES(:environment,:organization,1) "
                "ON CONFLICT(environment_id,organization_id) DO UPDATE "
                "SET sequence=model_gateway.directory_sequence.sequence+1 "
                "RETURNING sequence"
            ),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO model_gateway.directory_commit(environment_id,organization_id,"
                "sequence,committed_at) VALUES(:environment,:organization,:sequence,now())"
            ),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "sequence": sequence,
            },
        )
        connection.execute(
            text(
                "INSERT INTO model_gateway.directory_version(environment_id,organization_id,"
                "model_id,version,sequence,document,source) VALUES(:environment,:organization,"
                ":model,:version,:sequence,:document,:source)"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "model": view.model_id,
                "version": int(view.version),
                "sequence": sequence,
                "document": view.model_dump(mode="json"),
                "source": source,
            },
        )

    @staticmethod
    def _checksum(content: dict[str, Any]) -> str:
        return export_checksum(content)

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: ModelView,
        *,
        event_type: str,
        object_ref: str,
        object_version: str,
        outcome: Outcome,
        evidence_refs: list[str],
        run_id: UUID | None = None,
    ) -> None:
        if self.audit is None:
            return
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=uuid4(),
                resource_id=view.model_id,
                event_type=event_type,
                run_id=run_id,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=object_version,
                outcome=outcome,
                evidence_refs=[EvidenceRef(item) for item in evidence_refs],
                retention_policy_id=view.definition.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def export_directory(
        self,
        context: TrustedExecutionContext,
        request: ModelDirectoryExportInput,
        key: str,
        visible_ids: list[UUID],
        scope_version: str,
        authentication: ExportAuthentication,
        guard: ScopeGuard | None = None,
    ) -> GovernanceExportResult:
        self._authorize(context, context.organization_id, "model.export")
        if request.purpose != context.purpose:
            raise PermissionError("目录导出用途与当前授权用途不一致")
        if scope_version != request.expected_scope_version:
            raise ModelScopeVersionConflict("当前会话范围版本已经变化")
        filters = directory_filters(request.filters.model_dump(mode="json"))
        payload: dict[str, JsonValue] = {
            "input": request.model_dump(mode="json"),
            "scope_version": scope_version,
            "visible_ids": [str(model_id) for model_id in sorted(visible_ids)],
        }
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            if guard is not None and set(guard(connection, visible_ids, context.action)) != set(
                visible_ids
            ):
                raise PermissionError("目录导出的模型授权已经变化，请重新读取目录")
            export_id, fresh = self._once(
                connection, context, "model.export", key, payload, uuid4()
            )
            if not fresh:
                return self._export_result(connection, context, export_id)
            commit = (
                connection.execute(
                    text(
                        "SELECT sequence,committed_at FROM model_gateway.directory_commit "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND committed_at=:as_of"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "as_of": request.as_of,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if commit is None:
                empty = (
                    connection.execute(
                        text(
                            "SELECT 1 FROM model_gateway.directory_commit "
                            "WHERE environment_id=:environment "
                            "AND organization_id=:organization LIMIT 1"
                        ),
                        {
                            "environment": context.environment_id,
                            "organization": context.organization_id,
                        },
                    ).scalar_one_or_none()
                    is None
                )
                if not empty:
                    raise ModelInputError("目录as_of没有对应提交水位")
                commit = {"sequence": 0, "committed_at": request.as_of}
            documents = self._documents(
                connection,
                context.environment_id,
                context.organization_id,
                visible_ids,
                cast(int, commit["sequence"]),
                {
                    "owner_id": request.filters.owner_id,
                    "status": request.filters.status,
                    "search": request.filters.search,
                },
                None,
                None,
                None,
            )
            models = [
                {"model_id": str(row["model_id"]), "version": str(row["document"]["version"])}
                for row in documents
            ]
            snapshot_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO model_gateway.directory_snapshot(environment_id,"
                    "organization_id,snapshot_id,sequence,as_of,filters,purpose,created_by,"
                    "scope_version,models) VALUES(:environment,:organization,:snapshot,"
                    ":sequence,:as_of,:filters,:purpose,:principal,:scope_version,:models) "
                    "ON CONFLICT(environment_id,organization_id,as_of) DO NOTHING"
                ).bindparams(bindparam("filters", type_=JSONB), bindparam("models", type_=JSONB)),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "snapshot": snapshot_id,
                    "sequence": commit["sequence"],
                    "as_of": commit["committed_at"],
                    "filters": filters,
                    "purpose": request.purpose,
                    "principal": context.executor_id,
                    "scope_version": int(scope_version),
                    "models": models,
                },
            )
            snapshot_pk = (
                connection.execute(
                    text(
                        "SELECT snapshot_id,created_by,purpose,filters,scope_version "
                        "FROM model_gateway.directory_snapshot "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND as_of=:as_of"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "as_of": commit["committed_at"],
                    },
                )
                .mappings()
                .one()
            )
            if (
                snapshot_pk["created_by"] != context.executor_id
                or snapshot_pk["purpose"] != request.purpose
                or int(snapshot_pk["scope_version"]) != int(scope_version)
                or directory_filters(snapshot_pk["filters"]) != filters
            ):
                raise ModelInputError("目录快照已经绑定其他导出主体或条件")
            snapshot_id = snapshot_pk["snapshot_id"]
            if self.runs is None:
                raise ValueError("目录导出尚未接入运行服务")
            if self.export_application_id is None or self.export_manifest_id is None:
                raise ValueError("目录导出缺少发布身份")
            run_request = CreateRunRequest(
                application_id=self.export_application_id,
                manifest_id=self.export_manifest_id,
                input=RunInput3(text="", resource_ids=[], variables={"export_id": str(export_id)}),
                purpose=request.purpose,
                deadline_at=datetime.now(UTC) + timedelta(seconds=self.export_run_lifetime_seconds),
            )
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection,
                context,
                run_request,
                f"model-export:{export_id}",
                self.export_queue,
                self.export_node_key,
            )
            step_id = connection.execute(
                text("SELECT step_id FROM runtime.job WHERE job_id=:job_id"),
                {"job_id": job_id},
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO model_gateway.export_job(environment_id,organization_id,"
                    "export_id,run_id,job_id,scope_snapshot_ref,principal_id,purpose,request_key,"
                    "request_hash,filters,state,models) VALUES("
                    ":environment,:organization,:export,:run,:job,:snapshot,:principal,:purpose,"
                    ":key,:digest,:filters,'Pending',:models)"
                ).bindparams(
                    bindparam("filters", type_=JSONB),
                    bindparam("models", type_=JSONB),
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "export": export_id,
                    "run": run.run_id,
                    "job": job_id,
                    "snapshot": snapshot_id,
                    "principal": context.executor_id,
                    "purpose": request.purpose,
                    "key": key,
                    "digest": parameter_digest(payload),
                    "filters": request.filters.model_dump(mode="json"),
                    "models": models,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.export_binding(environment_id,organization_id,"
                    "export_id,run_id,step_id,job_id) VALUES(:environment,:organization,:export,"
                    ":run,:step,:job)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "export": export_id,
                    "run": run.run_id,
                    "step": step_id,
                    "job": job_id,
                },
            )
            ModelExportAuthorityStore().save(
                connection,
                ExportAuthorization(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    export_id=export_id,
                    run_id=run.run_id,
                    step_id=step_id,
                    job_id=job_id,
                    principal_id=context.executor_id,
                    scope_version=scope_version,
                    policy_version=context.policy_version,
                    session_scope_id=(
                        authentication.session_scope.scope_id
                        if authentication.session_scope is not None
                        else None
                    ),
                    purpose=context.purpose,
                    authenticated_identity=authentication.authenticated_identity,
                    execution_context=context,
                    session_scope=authentication.session_scope,
                    request_hash=parameter_digest(payload),
                    models=tuple(ExportModelBinding.model_validate(item) for item in models),
                ),
            )
            return GovernanceExportResult(
                export_id=export_id,
                run_id=run.run_id,
                job_id=job_id,
                scope_snapshot_ref=snapshot_id,
                state=State.Pending,
                result_ref=None,
                checksum=None,
                error=None,
            )

    def checksum(self, content: dict[str, Any]) -> str:
        return self._checksum(content)

    def build_export_document(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        *,
        export_id: UUID,
        snapshot_id: UUID,
        run_id: UUID,
        step_id: UUID,
        job_id: UUID,
        scope_version: int,
        filters: dict[str, Any],
        purpose: str,
        as_of: datetime,
        watermark: int,
        visible_ids: list[UUID],
        guard: ScopeGuard | None = None,
    ) -> dict[str, Any]:
        if guard is not None and set(guard(connection, visible_ids, "model.export")) != set(
            visible_ids
        ):
            raise PermissionError("目录导出的模型授权已经变化，请重新读取目录")
        documents = self._documents(
            connection,
            environment_id,
            organization_id,
            visible_ids,
            watermark,
            directory_filters(filters),
            None,
            None,
            None,
        )
        backfilled = [row for row in documents if row["source"] == "Backfilled"]
        return {
            "schema_version": EXPORT_RESULT_VERSION,
            "environment_id": str(environment_id),
            "organization_id": str(organization_id),
            "export_id": str(export_id),
            "snapshot_id": str(snapshot_id),
            "run_id": str(run_id),
            "step_id": str(step_id),
            "job_id": str(job_id),
            "scope_version": scope_version,
            "as_of": as_of.isoformat(),
            "watermark": watermark,
            "filters": dict(filters),
            "purpose": purpose,
            "generated_at": datetime.now(UTC).isoformat(),
            "models": [
                {
                    "model_id": str(row["model_id"]),
                    "version": str(row["document"]["version"]),
                    "document": row["document"],
                }
                for row in documents
            ],
            "history": {
                "basis": "model_gateway.directory_version",
                "prior_versions": sorted({str(row["document"]["version"]) for row in backfilled}),
                "note": (
                    "0025迁移之前的历史版本内容未知，不根据当前文档推测" if backfilled else None
                ),
                "backfilled": bool(backfilled),
            },
        }

    def _export_result(
        self, connection: Connection, context: TrustedExecutionContext, export_id: UUID
    ) -> GovernanceExportResult:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM model_gateway.export_job WHERE environment_id=:environment "
                    "AND organization_id=:organization AND export_id=:export"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "export": export_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ModelUnavailable("当前范围没有对应导出任务")
        error = None
        if row["state"] == "Failed" and row["error"] is not None:
            error = row["error"]
        return GovernanceExportResult(
            export_id=row["export_id"],
            run_id=row["run_id"],
            job_id=row["job_id"],
            scope_snapshot_ref=row["scope_snapshot_ref"],
            state=State(row["state"]),
            result_ref=row["result_ref"],
            checksum=row["checksum"],
            error=error,
        )

    def export_result(
        self,
        context: TrustedExecutionContext,
        export_id: UUID,
        visible_ids: list[UUID],
        guard: ScopeGuard | None = None,
    ) -> GovernanceExportResult:
        self._authorize(context, context.organization_id, "model.export")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            row = self.export_row_in_transaction(connection, context, export_id)
            self.authorize_export_in_transaction(connection, context, row, visible_ids, guard)
            if row["state"] == "Ready":
                content = self.export_content_in_transaction(connection, context, row)
                if self._checksum(content) != row["checksum"]:
                    raise ValueError("导出内容与登记校验和不一致")
            return self._result_view(row)

    def export_row_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        export_id: UUID,
    ) -> RowMapping:
        row = (
            connection.execute(
                text(
                    "SELECT export_id,run_id,job_id,scope_snapshot_ref,state,result_ref,"
                    "checksum,error,models,content FROM model_gateway.export_job "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND export_id=:export"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "export": export_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ModelUnavailable("当前范围没有对应导出任务")
        return row

    def authorize_export_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        visible_ids: list[UUID],
        guard: ScopeGuard | None,
    ) -> None:
        models = cast(list[dict[str, Any]], row["models"] or [])
        exported = {UUID(str(item["model_id"])) for item in models}
        if guard is not None:
            if not exported <= set(guard(connection, sorted(exported), context.action)):
                raise PermissionError("导出结果包含当前授权之外的模型")
        elif not exported <= set(visible_ids):
            raise PermissionError("导出结果包含当前授权之外的模型")

    def export_content_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> dict[str, Any]:
        if row["content"] is not None:
            return dict(row["content"])
        if self.results is None:
            raise ValueError("目录导出结果尚未接入结果存储")
        if row["result_ref"] is None:
            raise ModelUnavailable("导出结果尚未就绪")
        scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
        result_ref = UUID(str(row["result_ref"]))
        stored = self.results.row(connection, scope, result_ref)
        step_id = connection.execute(
            text(
                "SELECT step_id FROM model_gateway.export_binding "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND export_id=:export_id AND run_id=:run_id AND job_id=:job_id"
            ),
            {**scope.parameters(), "export_id": row["export_id"], "job_id": row["job_id"]},
        ).scalar_one()
        if (
            stored["resource_type"] not in {"step_output", "step"}
            or stored["object_id"] != step_id
            or stored["schema_id"] != EXPORT_RESULT_SCHEMA_REF
            or stored["schema_version"] != EXPORT_RESULT_VERSION
        ):
            raise ValueError("模型导出结果与原步骤或登记Schema不一致")
        result = self.results.read(connection, scope, result_ref)
        content = dict(result.content)
        expected = {
            "export_id": row["export_id"],
            "snapshot_id": row["scope_snapshot_ref"],
            "run_id": row["run_id"],
            "step_id": step_id,
            "job_id": row["job_id"],
        }
        if any(content[name] != str(value) for name, value in expected.items()):
            raise ValueError("模型导出内容与原绑定不一致")
        return content

    def export_content(
        self,
        context: TrustedExecutionContext,
        export_id: UUID,
        visible_ids: list[UUID],
        guard: ScopeGuard | None = None,
    ) -> dict[str, Any]:
        self._authorize(context, context.organization_id, "model.export")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            row = self.export_row_in_transaction(connection, context, export_id)
            self.authorize_export_in_transaction(connection, context, row, visible_ids, guard)
            if row["state"] != "Ready":
                raise ModelUnavailable("导出结果尚未就绪")
            content = self.export_content_in_transaction(connection, context, row)
            if self._checksum(content) != row["checksum"]:
                raise ValueError("导出内容与登记校验和不一致")
            for item in content["models"]:
                ModelView.model_validate(item["document"])
            return content

    def _result_view(self, row: RowMapping) -> GovernanceExportResult:
        error = None
        if row["state"] == "Failed" and row["error"] is not None:
            error = row["error"]
        return GovernanceExportResult(
            export_id=row["export_id"],
            run_id=row["run_id"],
            job_id=row["job_id"],
            scope_snapshot_ref=row["scope_snapshot_ref"],
            state=State(row["state"]),
            result_ref=row["result_ref"],
            checksum=row["checksum"],
            error=error,
        )

    def begin_command(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        payload: dict[str, JsonValue],
        object_id: UUID,
    ) -> tuple[UUID, bool]:
        return self._once(connection, context, operation, key, payload, object_id)

    def save_version(self, connection: Connection, view: ModelView, expected_version: str) -> None:
        self._save(connection, view, expected_version)

    def record_verification_started(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: ModelView,
        verification_id: UUID,
    ) -> None:
        self._audit(
            connection,
            context,
            view,
            event_type="model_verification_started",
            object_ref=f"model:{view.model_id}:verification:{verification_id}",
            object_version=view.version,
            outcome=Outcome.Accepted,
            evidence_refs=[f"verification:{verification_id}"],
        )

    def record_verification_cancelled(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: ModelView,
        run_id: UUID,
    ) -> None:
        self._audit(
            connection,
            context,
            view,
            event_type="model_verification_cancelled",
            object_ref=f"model:{view.model_id}:verification:{view.verification_ref}",
            object_version=view.version,
            outcome=Outcome.Succeeded,
            evidence_refs=[f"run:{run_id}"],
        )

    def record_verification_reviewed(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: ModelView,
        review: ModelVerificationReviewView,
    ) -> None:
        self._audit(
            connection,
            context,
            view,
            event_type="model_verification_reviewed",
            object_ref=f"model:{view.model_id}:verification:{review.verification_id}",
            object_version=view.version,
            outcome=Outcome.Succeeded,
            evidence_refs=[f"review:{review.review_id}", f"run:{review.run_id}"],
            run_id=review.run_id,
        )

    def _once(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        payload: dict[str, JsonValue],
        object_id: UUID,
    ) -> tuple[UUID, bool]:
        if not 1 <= len(key) <= 128:
            raise ModelInputError("模型管理幂等键长度无效")
        self.set_scope(connection, context.environment_id, context.organization_id)
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "operation": operation,
            "key": key,
            "digest": parameter_digest(payload),
            "object": object_id,
            "payload": payload,
        }
        created = connection.execute(
            text(
                "INSERT INTO model_gateway.command(environment_id,organization_id,principal_id,"
                "operation,client_key,request_hash,object_id,request_document) "
                "VALUES(:environment,:organization,:principal,:operation,:key,"
                ":digest,:object,:payload) "
                "ON CONFLICT DO NOTHING "
                "RETURNING object_id"
            ).bindparams(bindparam("payload", type_=JSONB)),
            values,
        ).scalar_one_or_none()
        if created is not None:
            return created, True
        prior = (
            connection.execute(
                text(
                    "SELECT object_id,request_hash FROM model_gateway.command "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND operation=:operation AND client_key=:key"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if prior["request_hash"] != values["digest"]:
            raise ModelCommandConflict("模型管理幂等键已经绑定其他输入")
        return prior["object_id"], False

    def _save(self, connection: Connection, view: ModelView, expected_version: str) -> None:
        changed = connection.execute(
            text(
                "UPDATE model_gateway.model_resource SET version=:version,revision=:revision,"
                "status=:status,document=:document WHERE environment_id=:environment "
                "AND organization_id=:organization AND model_id=:model AND version=:expected "
                "RETURNING model_id"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "model": view.model_id,
                "version": int(view.version),
                "revision": int(view.revision),
                "status": view.status.value,
                "document": view.model_dump(mode="json"),
                "expected": int(expected_version),
            },
        ).scalar_one_or_none()
        if changed is None:
            raise ModelVersionConflict("模型资源版本已经变化")
        self._record_version(connection, view, "Recorded")

    def _revision(self, connection: Connection, view: ModelView, actor: UUID) -> None:
        connection.execute(
            text(
                "INSERT INTO model_gateway.model_revision(environment_id,organization_id,model_id,"
                "revision,configuration_ref,definition,created_by) "
                "VALUES(:environment,:organization,"
                ":model,:revision,:configuration,:definition,:actor)"
            ).bindparams(bindparam("definition", type_=JSONB)),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "model": view.model_id,
                "revision": int(view.revision),
                "configuration": uuid4(),
                "definition": view.definition.model_dump(mode="json"),
                "actor": actor,
            },
        )

    def create(
        self, context: TrustedExecutionContext, request: ModelCreateInput, key: str
    ) -> ModelView:
        self._authorize(context, context.organization_id, "model.create")
        with self.engine.begin() as connection:
            model_id, fresh = self._once(
                connection, context, "model.create", key, request.model_dump(mode="json"), uuid4()
            )
            if not fresh:
                return self.current(
                    connection, context.environment_id, context.organization_id, model_id
                )
            now = datetime.now(UTC)
            view = ModelView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                model_id=model_id,
                version="1",
                created_at=now,
                created_by=context.executor_id,
                updated_at=now,
                name=request.name,
                owner_id=request.owner_id,
                revision="1",
                definition=request.definition,
                status=ModelStatus.Draft,
                verification_state=VerificationState.NOT_RUN,
                verification_ref=None,
                verification_revision=None,
                active_configuration=None,
                exit_plan=None,
                last_access_request_ref=None,
                impact_snapshot_ref=None,
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.model_resource(environment_id,organization_id,"
                    "model_id,version,revision,status,document) VALUES(:environment,:organization,"
                    ":model,1,1,'Draft',:document)"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    "environment": view.environment_id,
                    "organization": view.organization_id,
                    "model": model_id,
                    "document": view.model_dump(mode="json"),
                },
            )
            self._revision(connection, view, context.executor_id)
            self._record_version(connection, view, "Recorded")
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def get(
        self, context: TrustedExecutionContext, model_id: UUID, revision: str | None = None
    ) -> ModelView:
        self._authorize(context, model_id, "model.read")
        with self.engine.begin() as connection:
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if revision is None or revision == view.revision:
                return view
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "model": model_id,
                "revision": int(revision),
            }
            definition = connection.execute(
                text(
                    "SELECT definition FROM model_gateway.model_revision "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model AND revision=:revision"
                ),
                values,
            ).scalar_one_or_none()
            if definition is None:
                raise ModelUnavailable("当前模型没有对应配置revision")
            verification = connection.execute(
                text(
                    "SELECT v.document FROM model_gateway.verification v JOIN runtime.run r "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                    "AND v.model_id=:model AND v.revision=:revision "
                    "ORDER BY r.created_at DESC,r.run_id DESC LIMIT 1"
                ),
                values,
            ).scalar_one_or_none()
            outcome = (
                CapabilityVerificationResult.model_validate(verification)
                if verification is not None
                else None
            )
            return ModelView.model_validate(
                {
                    **view.model_dump(),
                    "revision": revision,
                    "definition": definition,
                    "verification_state": outcome.status if outcome else VerificationState.NOT_RUN,
                    "verification_ref": outcome.verification_id if outcome else None,
                    "verification_revision": revision if outcome else None,
                }
            )

    def patch(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: ModelPatchInput,
        expected_version: str,
        key: str,
    ) -> ModelView:
        self._authorize(context, model_id, "model.update")
        validate_model_patch_input(request)
        payload: dict[str, JsonValue] = {
            "model_id": str(model_id),
            "expected_version": expected_version,
            "input": request.model_dump(mode="json", exclude_unset=True),
        }
        with self.engine.begin() as connection:
            _, fresh = self._once(connection, context, "model.update", key, payload, model_id)
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if view.version != expected_version:
                raise ModelVersionConflict("模型资源版本已经变化")
            updates = request.model_dump(exclude_unset=True)
            if request.definition is not None and request.definition != view.definition:
                updates.update(
                    {
                        "revision": str(int(view.revision) + 1),
                        "verification_state": VerificationState.NOT_RUN,
                        "verification_ref": None,
                        "verification_revision": None,
                    }
                )
                if view.status == ModelStatus.Verified:
                    updates["status"] = ModelStatus.Draft
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    **updates,
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                }
            )
            self._save(connection, updated, expected_version)
            if updated.revision != view.revision:
                self._revision(connection, updated, context.executor_id)
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def enable(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: CapabilityEnableInput,
        expected_version: str,
        key: str,
    ) -> ModelView:
        self._authorize(context, model_id, "model.enable")
        payload: dict[str, JsonValue] = {
            "model_id": str(model_id),
            "expected_version": expected_version,
            "input": request.model_dump(mode="json"),
        }
        with self.engine.begin() as connection:
            _, fresh = self._once(connection, context, "model.enable", key, payload, model_id)
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if (view.version, view.revision) != (expected_version, request.revision):
                raise ModelVersionConflict("模型资源或配置revision已经变化")
            verification = self.verification(
                connection,
                context.environment_id,
                context.organization_id,
                request.verification_ref,
            )
            if (
                verification.resource_id != model_id
                or verification.revision != view.revision
                or verification.status != VerificationState.Passed
                or view.verification_ref != verification.verification_id
                or view.verification_revision is None
                or view.verification_revision.root != view.revision
            ):
                raise ModelInputError("当前配置尚未通过指定验证")
            if (
                not verification.call_ids
                or not verification.checks
                or any(
                    check.required and check.status != Status.Passed
                    for check in verification.checks
                )
            ):
                raise ModelInputError("模型验证缺少实际调用或必需检查依据")
            active = ModelActiveConfiguration(
                revision=view.revision,
                definition=view.definition,
                verification_ref=verification.verification_id,
                policy_version=context.policy_version,
                activated_at=datetime.now(UTC),
                activated_by=context.executor_id,
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.activation(environment_id,organization_id,"
                    "activation_id,"
                    "model_id,revision,verification_id,document) VALUES(:environment,:organization,"
                    ":activation,:model,:revision,:verification,:document)"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "activation": uuid4(),
                    "model": model_id,
                    "revision": int(view.revision),
                    "verification": verification.verification_id,
                    "document": active.model_dump(mode="json"),
                },
            )
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "status": ModelStatus.Enabled,
                    "active_configuration": active,
                    "exit_plan": None,
                }
            )
            self._save(connection, updated, expected_version)
            self._audit(
                connection,
                context,
                updated,
                event_type="model_enabled",
                object_ref=f"model:{model_id}",
                object_version=updated.version,
                outcome=Outcome.Succeeded,
                evidence_refs=[f"verification:{verification.verification_id}"],
            )
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def verification(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        verification_id: UUID,
    ) -> CapabilityVerificationResult:
        self.set_scope(connection, environment_id, organization_id)
        document = connection.execute(
            text(
                "SELECT document FROM model_gateway.verification WHERE environment_id=:environment "
                "AND organization_id=:organization AND verification_id=:verification"
            ),
            {
                "environment": environment_id,
                "organization": organization_id,
                "verification": verification_id,
            },
        ).scalar_one_or_none()
        if document is None:
            raise ModelUnavailable("当前范围没有对应模型验证")
        return CapabilityVerificationResult.model_validate(document)

    def record_response(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        reply: ProviderReply,
    ) -> UUID:
        self.set_scope(connection, environment_id, organization_id)
        values = {
            "environment": environment_id,
            "organization": organization_id,
            "call": reply.call_id,
            "source": reply.source_key,
            "reference": uuid4(),
            "document": reply.model_dump(mode="json"),
        }
        connection.execute(
            text(
                "INSERT INTO model_gateway.response(environment_id,organization_id,response_ref,"
                "call_id,source_key,document) VALUES(:environment,:organization,:reference,:call,"
                ":source,:document) ON CONFLICT(environment_id,organization_id,call_id,source_key) "
                "DO NOTHING"
            ).bindparams(bindparam("document", type_=JSONB)),
            values,
        )
        stored = (
            connection.execute(
                text(
                    "SELECT response_ref,document FROM model_gateway.response "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND call_id=:call AND source_key=:source"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if stored["document"] != values["document"]:
            raise ModelCommandConflict("原模型响应来源已经绑定其他内容")
        return stored["response_ref"]

    def record_verification(
        self,
        context: TrustedExecutionContext,
        result: CapabilityVerificationResult,
        required_checks: frozenset[str],
        *,
        connection: Connection | None = None,
    ) -> ModelView:
        self._authorize(context, result.resource_id, "model.verify")
        if (result.environment_id, result.organization_id, result.resource_kind.value) != (
            context.environment_id,
            context.organization_id,
            "MODEL",
        ):
            raise PermissionError("模型验证结果超出当前范围")
        if connection is not None and not connection.in_transaction():
            raise ModelInputError("模型验证结果登记需要当前事务")
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            initiator = connection.execute(
                text(
                    "SELECT initiator_id FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run FOR UPDATE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": result.run_id,
                },
            ).scalar_one()
            if initiator != context.initiator_id:
                raise PermissionError("模型验证任务不属于当前可信发起范围")
            view = self.current(
                connection, context.environment_id, context.organization_id, result.resource_id
            )
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "verification": result.verification_id,
                "model": result.resource_id,
                "revision": int(result.revision),
                "run": result.run_id,
                "document": result.model_dump(mode="json"),
                "checks": sorted(required_checks),
            }
            previous = (
                connection.execute(
                    text(
                        "SELECT document,required_checks FROM model_gateway.verification "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND verification_id=:verification"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            actual_required = frozenset(check.check_id for check in result.checks if check.required)
            if not required_checks or actual_required != required_checks:
                raise ModelInputError("模型验证检查集合与固定Profile不一致")
            if previous is None and result.status != VerificationState.Pending:
                raise ModelInputError("模型验证必须具有已登记的原任务和Profile")
            if previous is not None:
                if previous["document"] == values["document"]:
                    return view
                original = CapabilityVerificationResult.model_validate(previous["document"])
                if (
                    previous["required_checks"] != values["checks"]
                    or original.profile_ref != result.profile_ref
                    or original.resource_id != result.resource_id
                    or original.revision != result.revision
                    or original.run_id != result.run_id
                    or original.status not in {VerificationState.Pending, VerificationState.Unknown}
                    or result.status
                    not in {
                        VerificationState.Passed,
                        VerificationState.Failed,
                        VerificationState.Unknown,
                    }
                ):
                    raise ModelInputError("模型验证结果不能更改原任务、Profile或已确定结论")
            if result.status == VerificationState.Passed:
                if result.result_ref is None:
                    raise ModelInputError("模型验证通过需要原运行结果")
                result_row = connection.execute(
                    text(
                        "SELECT content,schema_id FROM runtime.result "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND run_id=:run AND result_ref=:result_ref"
                    ),
                    {**values, "result_ref": UUID(result.result_ref)},
                ).one_or_none()
                if (
                    result_row is None
                    or result_row.schema_id
                    != "urn:senly:lld:capabilities:1.0.0#/$defs/CapabilityVerificationResult"
                    or result_row.content != result.model_dump(mode="json")
                ):
                    raise ModelInputError("模型验证结论与原运行结果不一致")
                passed = {
                    check.check_id
                    for check in result.checks
                    if check.required and check.status == Status.Passed and check.evidence_refs
                }
                if (
                    not required_checks <= passed
                    or not result.call_ids
                    or len(result.call_ids) != len(set(result.call_ids))
                ):
                    raise ModelInputError("模型验证缺少Profile要求的实际检查依据")
                revision = connection.execute(
                    text(
                        "SELECT definition,configuration_ref FROM model_gateway.model_revision "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND model_id=:model AND revision=:revision"
                    ),
                    values,
                ).one()
                definition = ModelConfiguration.model_validate(revision.definition)
                for call_id in result.call_ids:
                    call = (
                        connection.execute(
                            text(
                                "SELECT * FROM metering.model_call "
                                "WHERE environment_id=:environment "
                                "AND organization_id=:organization "
                                "AND call_id=:call AND run_id=:run"
                            ),
                            {**values, "call": call_id},
                        )
                        .mappings()
                        .one()
                    )
                    configuration = ModelCallConfiguration.model_validate(call["configuration"])
                    if (
                        call["model_id"] != result.resource_id
                        or call["model_revision"] != int(result.revision)
                        or call["send_state"] != "Sent"
                        or call["usage_state"] not in {"Known", "Reconciled"}
                        or call["actual_amount"] is None
                        or configuration.configuration_ref != revision.configuration_ref
                        or configuration.model_id != result.resource_id
                        or configuration.model_revision != result.revision
                        or configuration.model_version != definition.model_version
                        or configuration.pricing_version != definition.pricing_version
                        or configuration.provider != definition.provider
                        or configuration.endpoint_ref != definition.endpoint_ref
                        or configuration.region != definition.region
                        or configuration.credential_ref != definition.credential_ref
                    ):
                        raise ModelInputError("验证调用缺少确切模型、配置、发送或用量依据")
                    reply = connection.execute(
                        text(
                            "SELECT document FROM model_gateway.response "
                            "WHERE environment_id=:environment AND organization_id=:organization "
                            "AND call_id=:call AND document->>'status'='Completed' "
                            "ORDER BY created_at DESC,response_ref DESC LIMIT 1"
                        ),
                        {**values, "call": call_id},
                    ).scalar_one()
                    actual = ProviderReply.model_validate(reply)
                    if actual.model_version != call["model_version"] or not actual.native_usage:
                        raise ModelInputError("模型验证没有取得对应版本的实际响应和原生用量")
            if previous is None:
                connection.execute(
                    text(
                        "INSERT INTO model_gateway.verification(environment_id,organization_id,"
                        "verification_id,model_id,revision,run_id,document,required_checks) "
                        "VALUES(:environment,:organization,:verification,:model,:revision,:run,"
                        ":document,:checks)"
                    ).bindparams(
                        bindparam("document", type_=JSONB), bindparam("checks", type_=ARRAY(Text))
                    ),
                    values,
                )
            else:
                connection.execute(
                    text(
                        "UPDATE model_gateway.verification SET document=:document "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND verification_id=:verification"
                    ).bindparams(bindparam("document", type_=JSONB)),
                    values,
                )
            if view.revision != result.revision:
                return view
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "verification_state": result.status,
                    "verification_ref": result.verification_id,
                    "verification_revision": result.revision,
                    "status": (
                        ModelStatus.Verified
                        if result.status == VerificationState.Passed
                        and view.status == ModelStatus.Draft
                        else view.status
                    ),
                }
            )
            self._save(connection, updated, view.version)
            self._audit(
                connection,
                context,
                updated,
                event_type="model_verification_recorded",
                object_ref=f"model:{view.model_id}:verification:{result.verification_id}",
                object_version=updated.version,
                outcome=(
                    Outcome.Succeeded
                    if result.status == VerificationState.Passed
                    else Outcome.Failed
                ),
                evidence_refs=[f"verification:{result.verification_id}"],
            )
            return self.current(
                connection, context.environment_id, context.organization_id, view.model_id
            )

    def read_verified_submission(
        self, context: TrustedExecutionContext, result: CapabilityVerificationResult
    ) -> ModelView:
        self._authorize(context, result.resource_id, "model.verify")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            stored = connection.execute(
                text(
                    "SELECT document FROM model_gateway.verification "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model AND verification_id=:verification"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "model": result.resource_id,
                    "verification": result.verification_id,
                },
            ).scalar_one_or_none()
            if stored is None or CapabilityVerificationResult.model_validate(stored) != result:
                raise ModelInputError("模型验证结论需要读取服务端原始结果")
            return self.current(
                connection, context.environment_id, context.organization_id, result.resource_id
            )

    def disable(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: ModelDisableInput,
        expected_version: str,
        key: str,
        existing_run_ids: tuple[UUID, ...] | None = None,
    ) -> ModelView:
        self._authorize(context, model_id, "model.disable")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            if existing_run_ids is None:
                existing_run_ids = (
                    self.bound_run_ids(connection, model_id)
                    if request.mode == Mode.NORMAL_EXIT
                    else ()
                )
            payload: dict[str, JsonValue] = {
                "model_id": str(model_id),
                "expected_version": expected_version,
                "input": request.model_dump(mode="json"),
                "existing_run_ids": [str(run_id) for run_id in sorted(existing_run_ids)],
            }
            _, fresh = self._once(connection, context, "model.disable", key, payload, model_id)
            if fresh and request.mode == Mode.NORMAL_EXIT:
                for run_id in sorted(existing_run_ids):
                    connection.execute(
                        text(
                            "SELECT run_id FROM runtime.run WHERE environment_id=:environment "
                            "AND organization_id=:organization AND run_id=:run FOR UPDATE"
                        ),
                        {
                            "environment": context.environment_id,
                            "organization": context.organization_id,
                            "run": run_id,
                        },
                    ).scalar_one()
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if (view.version, view.revision) != (expected_version, request.revision):
                raise ModelVersionConflict("模型资源或配置revision已经变化")
            exit_plan = None
            status = ModelStatus.Disabled
            if request.mode == Mode.NORMAL_EXIT:
                if (
                    view.status != ModelStatus.Enabled
                    or request.effective_at is None
                    or request.effective_at <= datetime.now(UTC)
                    or request.existing_run_set_ref is None
                    or request.continuation_policy_ref is None
                ):
                    raise ModelInputError("正常退出需要已启用模型、生效期限及完整存量规则")
                exit_plan = ModelExitPlan(
                    effective_at=request.effective_at,
                    existing_run_set_ref=request.existing_run_set_ref,
                    continuation_policy_ref=request.continuation_policy_ref,
                    owner_id=request.owner_id,
                    decision_ref=uuid4(),
                )
                status = ModelStatus.Retiring
                for run_id in sorted(existing_run_ids):
                    connection.execute(
                        text(
                            "INSERT INTO model_gateway.exit_run(environment_id,organization_id,"
                            "model_id,decision_ref,run_id) "
                            "VALUES(:environment,:organization,:model,"
                            ":decision,:run)"
                        ),
                        {
                            "environment": context.environment_id,
                            "organization": context.organization_id,
                            "model": model_id,
                            "decision": exit_plan.decision_ref,
                            "run": run_id,
                        },
                    )
            elif existing_run_ids:
                raise ModelInputError("紧急停用不接受继续调用清单")
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "status": status,
                    "exit_plan": exit_plan,
                    "impact_snapshot_ref": request.impact_snapshot_ref,
                }
            )
            self._save(connection, updated, expected_version)
            self._audit(
                connection,
                context,
                updated,
                event_type="model_state_changed",
                object_ref=f"model:{model_id}",
                object_version=updated.version,
                outcome=Outcome.Succeeded,
                evidence_refs=[f"impact:{request.impact_snapshot_ref}"],
            )
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def verifications(
        self, context: TrustedExecutionContext, model_id: UUID
    ) -> list[CapabilityVerificationResult]:
        self._authorize(context, model_id, "model.read")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            documents = connection.execute(
                text(
                    "SELECT v.document FROM model_gateway.verification v JOIN runtime.run r "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                    "AND v.model_id=:model ORDER BY r.created_at DESC,v.verification_id DESC"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "model": model_id,
                },
            ).scalars()
            return [CapabilityVerificationResult.model_validate(item) for item in documents]

    def bound_run_ids(self, connection: Connection, model_id: UUID) -> tuple[UUID, ...]:
        if not connection.in_transaction():
            raise ModelInputError("读取模型绑定需要调用方当前事务")
        return tuple(
            connection.execute(
                text(
                    "SELECT run_id FROM model_gateway.run_binding WHERE environment_id="
                    "current_setting('senly.environment_id')::uuid AND organization_id="
                    "current_setting('senly.organization_id')::uuid AND model_id=:model "
                    "ORDER BY run_id"
                ),
                {"model": model_id},
            ).scalars()
        )
