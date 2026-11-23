from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import (
    EvidenceRef,
    GovernanceExportResult,
    IntegrityState,
    Outcome,
)
from senly.contracts.identity_models import IdentityDirectoryExportInput
from senly.contracts.models import CreateRunRequest, RunInput3
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.directory import Authorize, CollectionAuthority, CurrentScope, IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.export_manifest import EXPORT_NODE_KEY, EXPORT_QUEUE, EXPORT_RESULT_SCHEMA_REF
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, RetentionPolicySource
from senly.identity.scopes import scope_is_current
from senly.model_gateway.export_worker import export_checksum
from senly.runtime.cursors import PageBinding
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService

EXPORT_KINDS = ("organizations", "identity-mappings", "workspaces", "credential-references")


class IdentityDirectoryExport:
    def __init__(
        self,
        directory: IdentityDirectory,
        runs: RunService,
        application_id: UUID,
        manifest_id: UUID,
        audit: AuditStore,
        policies: RetentionPolicySource,
    ) -> None:
        identity_url = directory.store.engine.url
        runtime_url = runs.engine.url
        identity_address = (
            identity_url.drivername,
            identity_url.host,
            identity_url.port,
            identity_url.database,
            identity_url.query,
        )
        runtime_address = (
            runtime_url.drivername,
            runtime_url.host,
            runtime_url.port,
            runtime_url.database,
            runtime_url.query,
        )
        if identity_address != runtime_address:
            raise ValueError("身份目录与导出任务必须使用同一数据库地址")
        self.directory = directory
        self.runs = runs
        self.application_id = application_id
        self.manifest_id = manifest_id
        self.audit = audit
        self.policies = policies
        if policies.mode != directory.authority.settings.mode:
            raise ValueError("导出审计政策来源与当前环境模式不符")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        policy: RetentionPolicy,
        export_id: UUID,
        run_id: UUID,
        step_id: UUID,
        operation: str,
    ) -> None:
        now = datetime.now(UTC)
        if (
            policy.environment_id != context.environment_id
            or policy.organization_id != context.organization_id
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        event_id = uuid4()
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=event_id,
                event_type=operation,
                run_id=run_id,
                step_id=step_id,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=now,
                object_ref=f"urn:senly:identity:directory-export:{export_id}",
                object_version="1",
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=policy.source_ref)],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _authorize(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        scope: SessionScope,
        kind: str,
        items: list[dict[str, Any]],
    ) -> None:
        store = self.directory.store
        authority = self.directory.authority
        if context.action != self.directory.resources[kind].permission_prefix + ".export":
            raise IdentityFailure(403, "IDENTITY_EXPORT_DENIED", "当前目录导出授权不符")
        require_current_authorization(
            connection,
            store,
            authority,
            context,
            context.organization_id,
            context.action,
            restricted_locks=True,
            authenticated_identity=identity,
        )
        record = authority.validate_current(
            identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        if identity.transport == "SESSION":
            if identity.session_digest is None:
                raise ValueError("身份导出缺少会话关联")
            if store.read_scope_in_transaction(connection, identity.session_digest) != scope:
                raise IdentityFailure(403, "IDENTITY_EXPORT_SCOPE_CHANGED", "当前会话范围已经变化")
        if (
            scope.environment_id != context.environment_id
            or scope.organization_id != context.organization_id
            or scope.purpose != context.purpose
            or scope.policy_version != context.policy_version
        ):
            raise IdentityFailure(403, "IDENTITY_EXPORT_SCOPE_CHANGED", "导出授权与会话范围不符")
        if not scope_is_current(scope, record, datetime.now(UTC)):
            raise IdentityFailure(403, "IDENTITY_EXPORT_SCOPE_CHANGED", "当前会话范围已经失效")
        permission = self.directory.resources[kind].permission_prefix + ".read"
        for item in [{"resource_id": context.organization_id}, *items]:
            resource_id = UUID(str(item["resource_id"]))
            current = authority.authorize_record(
                record,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=resource_id,
                    action=permission,
                    purpose=context.purpose,
                    delegation_id=context.delegation_id,
                ),
                lambda issuer, subject: store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True
                ),
            )
            require_current_authorization(
                connection,
                store,
                authority,
                current,
                resource_id,
                permission,
                restricted_locks=True,
                authenticated_identity=identity,
            )

    @staticmethod
    def _lock_directory(
        connection: Connection,
        context: TrustedExecutionContext,
        kind: str,
        filters: dict[str, str],
    ) -> None:
        connection.execute(
            text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "kind": kind,
            },
        )
        if kind == "identity-mappings" and "region_ref" in filters:
            connection.execute(
                text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "kind": "organizations",
                },
            )

    def _snapshot(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        kind: str,
        filters: dict[str, str],
        selected: list[UUID],
        as_of: datetime,
        identity: AuthenticatedIdentity,
    ) -> list[dict[str, Any]]:
        resource = self.directory.resources[kind]
        store = self.directory.store
        authority = self.directory.authority
        record = authority.validate_current(
            identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        page = None
        rows: list[RowMapping] = []
        while True:
            batch = self.directory.list_rows_in_transaction(
                connection, context, resource, filters, 100, as_of, page
            )
            rows.extend(batch[:100])
            if len(batch) <= 100:
                break
            last = batch[99]
            page = PageBinding(
                kind="run_page",
                principal_id=context.executor_id,
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                policy_version=context.policy_version,
                filters_digest="export",
                created_at=last["created_at"],
                run_id=last["resource_id"],
                as_of=as_of,
            )
        selected_set = set(selected)
        if len(selected_set) != len(selected):
            raise IdentityFailure(422, "IDENTITY_EXPORT_SELECTION_INVALID", "导出选择包含重复对象")
        matched: list[RowMapping] = []
        for row in rows:
            if selected_set and row["resource_id"] not in selected_set:
                continue
            decision = authority.check_authorization(
                record,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=row["resource_id"],
                    action=resource.permission_prefix + ".read",
                    purpose=context.purpose,
                    delegation_id=context.delegation_id,
                ),
                lambda issuer, subject: store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True
                ),
            )
            if not isinstance(decision, IdentityFailure):
                matched.append(row)
        if selected_set and {row["resource_id"] for row in matched} != selected_set:
            raise IdentityFailure(
                409, "IDENTITY_EXPORT_SELECTION_CHANGED", "导出选择与当前筛选不符"
            )
        result: list[dict[str, Any]] = []
        for row in matched:
            document = self.directory.decode(resource, row["payload"]).model_dump(mode="json")
            result.append(
                {
                    "resource_id": str(row["resource_id"]),
                    "version": document["version"],
                    "document": document,
                }
            )
        return result

    def create(
        self,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        scope: SessionScope,
        kind: str,
        body: IdentityDirectoryExportInput,
        key: str,
    ) -> GovernanceExportResult:
        if body.purpose != scope.purpose or body.expected_scope_version != scope.scope_version:
            raise IdentityFailure(
                409, "IDENTITY_EXPORT_SCOPE_CHANGED", "导出用途或范围版本已经变化"
            )
        resource = self.directory.resources[kind]
        filters = cast(dict[str, str], body.filters.model_dump(mode="json", exclude_none=True))
        parameters = {parameter.name: parameter for parameter in resource.query_parameters}
        if set(filters) - set(parameters):
            raise IdentityFailure(422, "IDENTITY_EXPORT_FILTER_INVALID", "导出筛选不适用于当前目录")
        for name, value in filters.items():
            self.directory.schemas.validate_reference(parameters[name].schema_ref, value)
        payload = {
            "input": body.model_dump(mode="json"),
            "scope": scope.model_dump(mode="json"),
            "identity": identity.model_dump(mode="json"),
        }
        digest = parameter_digest(cast(dict[str, JsonValue], payload))
        now = datetime.now(UTC)
        policy = self.policies.current(context)
        with self.runs.engine.begin() as connection:
            set_scope(
                connection, RunScope(context.environment_id, context.organization_id, uuid4())
            )
            lock_key = f"{context.environment_id}:{context.organization_id}:"
            lock_key += f"{context.executor_id}:{kind}:{key}"
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": lock_key}
            )
            prior = (
                connection.execute(
                    text(
                        "SELECT * FROM identity.directory_export WHERE environment_id=:environment "
                        "AND organization_id=:organization AND principal_id=:principal "
                        "AND resource_kind=:kind AND request_key=:key"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "kind": kind,
                        "key": key,
                    },
                )
                .mappings()
                .one_or_none()
            )
            self._authorize(connection, context, identity, scope, kind, [])
            self._lock_directory(connection, context, kind, filters)
            self._authorize(connection, context, identity, scope, kind, [])
            self._authorize(
                connection,
                context,
                identity,
                scope,
                kind,
                [{"resource_id": value} for value in body.selected_ids],
            )
            now = datetime.now(UTC)
            if prior is not None:
                if prior["request_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "导出请求与原请求不一致")
                self._authorize(connection, context, identity, scope, kind, prior["items"])
                self.validate_original(connection, prior)
                return self._view(prior)
            items = self._snapshot(
                connection, context, kind, filters, body.selected_ids, now, identity
            )
            self._authorize(connection, context, identity, scope, kind, items)
            export_id, snapshot_id = uuid4(), uuid4()
            request = CreateRunRequest(
                application_id=self.application_id,
                manifest_id=self.manifest_id,
                input=RunInput3(text="", resource_ids=[], variables={"export_id": str(export_id)}),
                purpose=body.purpose,
                deadline_at=now + timedelta(minutes=15),
            )
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection,
                context,
                request,
                f"identity-export:{export_id}",
                EXPORT_QUEUE,
                EXPORT_NODE_KEY,
            )
            step_id = connection.execute(
                text(
                    "SELECT step_id FROM runtime.job WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run AND job_id=:job"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": run.run_id,
                    "job": job_id,
                },
            ).scalar_one()
            authority = {
                "identity": identity.model_dump(mode="json"),
                "context": context.model_dump(mode="json"),
                "scope": scope.model_dump(mode="json"),
                "items": items,
                "request_hash": digest,
                "export_id": str(export_id),
                "run_id": str(run.run_id),
                "step_id": str(step_id),
                "job_id": str(job_id),
            }
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "export": export_id,
                "run": run.run_id,
                "step": step_id,
                "job": job_id,
                "snapshot": snapshot_id,
                "principal": context.executor_id,
                "kind": kind,
                "purpose": body.purpose,
                "scope_version": int(scope.scope_version),
                "policy_version": int(scope.policy_version),
                "key": key,
                "request_hash": digest,
                "filters": filters,
                "selected": [str(value) for value in body.selected_ids],
                "items": items,
                "identity": authority["identity"],
                "context": authority["context"],
                "scope": authority["scope"],
                "authority_hash": parameter_digest(cast(dict[str, JsonValue], authority)),
                "created_at": now,
            }
            statement = text(
                "INSERT INTO identity.directory_export(environment_id,organization_id,export_id,"
                "run_id,step_id,job_id,snapshot_id,principal_id,resource_kind,purpose,scope_version,"
                "policy_version,request_key,request_hash,filters,selected_ids,items,"
                "authenticated_identity,execution_context,session_scope,authority_hash,state,"
                "created_at) VALUES (:environment,:organization,:export,:run,:step,:job,:snapshot,"
                ":principal,:kind,:purpose,:scope_version,:policy_version,:key,:request_hash,"
                ":filters,:selected,:items,:identity,:context,:scope,:authority_hash,'Pending',"
                ":created_at) RETURNING *"
            ).bindparams(
                *(
                    bindparam(name, type_=JSONB)
                    for name in ("filters", "selected", "items", "identity", "context", "scope")
                )
            )
            row = connection.execute(statement, values).mappings().one()
            self._audit(connection, context, policy, export_id, run.run_id, step_id, context.action)
            return self._view(row)

    @staticmethod
    def _view(row: RowMapping) -> GovernanceExportResult:
        return GovernanceExportResult.model_validate(
            {
                "export_id": row["export_id"],
                "run_id": row["run_id"],
                "job_id": row["job_id"],
                "scope_snapshot_ref": row["snapshot_id"],
                "state": row["state"],
                "result_ref": row["result_ref"],
                "checksum": row["checksum"],
                "error": row["error"],
            }
        )

    def validate_original(self, connection: Connection, row: RowMapping) -> None:
        context = TrustedExecutionContext.model_validate(row["execution_context"])
        identity = AuthenticatedIdentity.model_validate(row["authenticated_identity"])
        scope = SessionScope.model_validate(row["session_scope"])
        authority = {
            "identity": identity.model_dump(mode="json"),
            "context": context.model_dump(mode="json"),
            "scope": scope.model_dump(mode="json"),
            "items": row["items"],
            "request_hash": row["request_hash"],
            "export_id": str(row["export_id"]),
            "run_id": str(row["run_id"]),
            "step_id": str(row["step_id"]),
            "job_id": str(row["job_id"]),
        }
        if parameter_digest(cast(dict[str, JsonValue], authority)) != row["authority_hash"]:
            raise ValueError("身份导出原授权摘要不一致")
        self._authorize(connection, context, identity, scope, row["resource_kind"], row["items"])
        self._lock_directory(connection, context, row["resource_kind"], row["filters"])
        self._authorize(connection, context, identity, scope, row["resource_kind"], row["items"])
        selected = [UUID(value) for value in row["selected_ids"]]
        current = self._snapshot(
            connection,
            context,
            row["resource_kind"],
            row["filters"],
            selected,
            datetime.now(UTC),
            identity,
        )
        if current != row["items"]:
            raise IdentityFailure(
                409, "IDENTITY_EXPORT_CONTENT_CHANGED", "导出目录或对象版本已经变化"
            )

    def run_once(self, environment_id: UUID, organization_id: UUID, owner: UUID) -> bool:
        with self.runs.engine.begin() as connection:
            scope = RunScope(environment_id, organization_id, uuid4())
            set_scope(connection, scope)
            pending = (
                connection.execute(
                    text(
                        "SELECT e.*,r.status AS run_status,j.fence,j.lease_until "
                        "FROM identity.directory_export e "
                        "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                        "JOIN runtime.job j USING(environment_id,organization_id,run_id,"
                        "step_id,job_id) "
                        "WHERE e.environment_id=:environment AND e.organization_id=:organization "
                        "AND e.state='Pending' ORDER BY e.created_at,e.export_id LIMIT 1"
                    ),
                    {"environment": environment_id, "organization": organization_id},
                )
                .mappings()
                .one_or_none()
            )
        if pending is None:
            return False
        if (
            pending["run_status"] not in {"Cancelled", "Failed"}
            and pending["fence"] > 0
            and pending["lease_until"] is not None
        ):
            if pending["lease_until"] > datetime.now(UTC):
                return False
        if pending["run_status"] in {"Cancelled", "Failed"} or pending["fence"] > 0:
            with self.runs.engine.begin() as connection:
                set_scope(connection, RunScope(environment_id, organization_id, pending["run_id"]))
                connection.execute(
                    text(
                        "UPDATE identity.directory_export SET state='Unknown' "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND export_id=:export AND state='Pending'"
                    ),
                    {
                        "environment": environment_id,
                        "organization": organization_id,
                        "export": pending["export_id"],
                    },
                )
            return True
        scope = RunScope(environment_id, organization_id, pending["run_id"])
        lease = self.runs.claim_step(scope, EXPORT_QUEUE, owner, 60)
        if lease is None:
            return False
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM identity.directory_export WHERE environment_id=:environment "
                        "AND organization_id=:organization AND export_id=:export "
                        "AND state='Pending'"
                    ),
                    {
                        "environment": environment_id,
                        "organization": organization_id,
                        "export": pending["export_id"],
                    },
                )
                .mappings()
                .one()
            )
            self.validate_original(connection, row)
            content = {
                "schema_version": "1.0.0",
                "environment_id": str(environment_id),
                "organization_id": str(organization_id),
                "export_id": str(row["export_id"]),
                "snapshot_id": str(row["snapshot_id"]),
                "run_id": str(row["run_id"]),
                "step_id": str(row["step_id"]),
                "job_id": str(row["job_id"]),
                "scope_version": str(row["scope_version"]),
                "policy_version": str(row["policy_version"]),
                "resource_kind": row["resource_kind"],
                "filters": row["filters"],
                "selected_ids": row["selected_ids"],
                "purpose": row["purpose"],
                "as_of": row["created_at"].isoformat(),
                "generated_at": datetime.now(UTC).isoformat(),
                "items": row["items"],
            }
            result_ref = uuid4()
            self.runs.results.save(
                connection,
                scope,
                result_ref=result_ref,
                resource_type="step_output",
                object_id=row["step_id"],
                version=1,
                schema_id=EXPORT_RESULT_SCHEMA_REF,
                schema_version="1.0.0",
                content=content,
            )
            connection.execute(
                text(
                    "UPDATE identity.directory_export SET state='Ready',result_ref=:result,"
                    "checksum=:checksum WHERE environment_id=:environment "
                    "AND organization_id=:organization AND export_id=:export AND state='Pending'"
                ),
                {
                    "result": str(result_ref),
                    "checksum": export_checksum(content),
                    "environment": environment_id,
                    "organization": organization_id,
                    "export": row["export_id"],
                },
            )
            self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
        return True

    def read(
        self,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        scope: SessionScope,
        kind: str,
        export_id: UUID,
        *,
        content: bool,
    ) -> GovernanceExportResult | dict[str, Any]:
        policy = self.policies.current(context) if content else None
        with self.runs.engine.begin() as connection:
            run_scope = RunScope(context.environment_id, context.organization_id, uuid4())
            set_scope(connection, run_scope)
            self._authorize(connection, context, identity, scope, kind, [])
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM identity.directory_export WHERE environment_id=:environment "
                        "AND organization_id=:organization AND resource_kind=:kind "
                        "AND export_id=:export"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "kind": kind,
                        "export": export_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(404, "IDENTITY_EXPORT_UNAVAILABLE", "当前范围没有对应导出")
            self._authorize(connection, context, identity, scope, kind, row["items"])
            self.validate_original(connection, row)
            if not content:
                return self._view(row)
            if row["state"] != "Ready" or row["result_ref"] is None:
                raise IdentityFailure(409, "IDENTITY_EXPORT_NOT_READY", "导出文件尚未就绪")
            run_scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            result = self.runs.results.read(connection, run_scope, UUID(row["result_ref"]))
            document = cast(dict[str, Any], result.content)
            if (
                str(result.schema_id) != EXPORT_RESULT_SCHEMA_REF
                or export_checksum(document) != row["checksum"]
            ):
                raise ValueError("身份导出文件完整性不符")
            if policy is None:
                raise ValueError("身份导出下载缺少审计政策")
            self._audit(
                connection,
                context,
                policy,
                export_id,
                row["run_id"],
                row["step_id"],
                context.action + ".download",
            )
            return document

    def read_request(
        self,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        scope: SessionScope,
        kind: str,
        request_key: str,
    ) -> GovernanceExportResult:
        with self.runs.engine.begin() as connection:
            set_scope(
                connection, RunScope(context.environment_id, context.organization_id, uuid4())
            )
            self._authorize(connection, context, identity, scope, kind, [])
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM identity.directory_export WHERE environment_id=:environment "
                        "AND organization_id=:organization AND principal_id=:principal "
                        "AND resource_kind=:kind AND request_key=:key"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "kind": kind,
                        "key": request_key,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(
                    404, "IDENTITY_EXPORT_REQUEST_UNAVAILABLE", "当前范围没有登记对应导出请求"
                )
            if SessionScope.model_validate(row["session_scope"]) != scope:
                raise IdentityFailure(403, "IDENTITY_EXPORT_SCOPE_CHANGED", "导出请求范围已经变化")
            self._authorize(connection, context, identity, scope, kind, row["items"])
            self.validate_original(connection, row)
            return self._view(row)


def install_identity_exports(
    application: FastAPI,
    service: IdentityDirectoryExport,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
    current_scope: CurrentScope,
) -> None:
    router = APIRouter(prefix="/api/v1")
    for kind in EXPORT_KINDS:
        resource = service.directory.resources[kind]
        commands = [item for item in resource.collection_commands if item.name == "export"]
        reads = [item for item in resource.collection_reads if item.name == "export"]
        if len(commands) != 1 or len(reads) != 1:
            raise ValueError("身份目录导出缺少正式接口定义")
        command = commands[0]
        read = reads[0]
        lookup = read.lookup_read()
        content_read = read.content_read()
        if lookup is None or content_read is None:
            raise ValueError("身份目录导出缺少原请求或内容读取定义")
        if read.permission != command.permission or lookup[1] != command.permission:
            raise ValueError("身份目录导出读取权限定义不一致")
        if content_read[1] != command.permission:
            raise ValueError("身份目录导出内容权限定义不一致")

        def register(
            name: str,
            permission: str,
            create_operation: str,
            status_operation: str,
            content_operation: str,
            lookup_operation: str,
            lookup_schema: str,
            content_schema: str,
            readback: str,
        ) -> None:
            def create(
                request: Request,
                body: IdentityDirectoryExportInput,
                key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
            ) -> GovernanceExportResult:
                service.directory.schemas.validate_reference(lookup_schema, key)
                context = collection_authority(request, permission)
                return service.create(
                    context,
                    trusted_request_identity(request),
                    current_scope(request),
                    name,
                    body,
                    key,
                )

            router.add_api_route(
                f"/{name}/export",
                create,
                methods=["POST"],
                status_code=202,
                response_model=GovernanceExportResult,
                operation_id=create_operation,
                openapi_extra={
                    "x-permission": permission,
                    "x-csrf-required-for-session": True,
                    "x-required-readback": readback,
                    "security": [{"session": []}, {"delegatedToken": []}],
                },
            )

            def by_request(
                request: Request,
                request_key: str = Query(
                    min_length=1, max_length=128, json_schema_extra={"$ref": lookup_schema}
                ),
            ) -> GovernanceExportResult:
                if (
                    set(request.query_params) != {"request_key"}
                    or len(request.query_params.getlist("request_key")) != 1
                ):
                    raise IdentityFailure(
                        422, "IDENTITY_EXPORT_QUERY_INVALID", "导出请求查询字段无效"
                    )
                service.directory.schemas.validate_reference(lookup_schema, request_key)
                context = collection_authority(request, permission)
                return service.read_request(
                    context,
                    trusted_request_identity(request),
                    current_scope(request),
                    name,
                    request_key,
                )

            router.add_api_route(
                f"/{name}/export",
                by_request,
                methods=["GET"],
                response_model=GovernanceExportResult,
                operation_id=lookup_operation,
                openapi_extra={
                    "x-permission": permission,
                    "security": [{"session": []}, {"delegatedToken": []}],
                },
            )

            def status(request: Request, id: UUID) -> GovernanceExportResult:
                context = collection_authority(request, permission)
                result = service.read(
                    context,
                    trusted_request_identity(request),
                    current_scope(request),
                    name,
                    id,
                    content=False,
                )
                if not isinstance(result, GovernanceExportResult):
                    raise TypeError("身份导出状态格式无效")
                return result

            def content(request: Request, id: UUID) -> JSONResponse:
                context = collection_authority(request, permission)
                result = service.read(
                    context,
                    trusted_request_identity(request),
                    current_scope(request),
                    name,
                    id,
                    content=True,
                )
                if not isinstance(result, dict):
                    raise TypeError("身份导出文件格式无效")
                return JSONResponse(
                    result,
                    headers={
                        "Content-Disposition": f'attachment; filename="identity-export-{id}.json"'
                    },
                )

            router.add_api_route(
                f"/{name}/export/{{id}}",
                status,
                methods=["GET"],
                response_model=GovernanceExportResult,
                operation_id=status_operation,
                openapi_extra={
                    "x-permission": permission,
                    "security": [{"session": []}, {"delegatedToken": []}],
                },
            )
            router.add_api_route(
                f"/{name}/export/{{id}}/content",
                content,
                methods=["GET"],
                operation_id=content_operation,
                responses={
                    200: {"content": {"application/json": {"schema": {"$ref": content_schema}}}}
                },
                openapi_extra={
                    "x-permission": permission,
                    "security": [{"session": []}, {"delegatedToken": []}],
                },
            )

        register(
            kind,
            command.permission,
            command.operation_identifier(resource.singular),
            read.operation_id,
            content_read[0],
            lookup[0],
            lookup[2].schema_ref,
            content_read[2],
            "list" + resource.plural,
        )
    application.include_router(router)
