from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import JsonValue
from sqlalchemy import MetaData, Table, func, insert, null, select, text, update
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import (
    EvidenceRef,
    GovernanceExportResult,
    IntegrityState,
    Outcome,
)
from senly.contracts.models import (
    Authority,
    BusinessState,
    CreateRunRequest,
    ErrorEnvelope,
    RunInput3,
)
from senly.contracts.personal_models import NotificationExportContent, NotificationExportInput
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft
from senly.identity.application import bearer
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    TrustedExecutionContext,
)
from senly.identity.scopes import scope_is_current
from senly.model_gateway.export_worker import export_checksum
from senly.personal.notifications import NotificationService
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.service import RunService

INPUT_REF = "urn:senly:simulation:notification-export-input:1.0.0"
RESULT_REF = "urn:senly:lld:personal:1.0.0#/$defs/NotificationExportContent"
QUEUE = "SIMULATED-notification-export"
NODE = "notification-export"
COMPLETION_RULE = "SIMULATED-notification-export-v1"
ACTION = "notification.export"
INPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "$id": INPUT_REF,
    "type": "object", "required": ["export_id"], "additionalProperties": False,
    "properties": {"export_id": {"type": "string", "format": "uuid"}},
}

Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]


def verify_result(
    results: ResultStore, connection: Connection, scope: RunScope, row: RowMapping,
) -> NotificationExportContent:
    stored = results.row(connection, scope, row["result_ref"])
    result = results.read(connection, scope, row["result_ref"])
    document = cast(dict[str, Any], result.content)
    content = NotificationExportContent.model_validate(document)
    if (
        (stored["resource_type"], stored["object_id"]) != ("step_output", row["step_id"])
        or (str(result.schema_id), result.schema_version) != (RESULT_REF, "1.0.0")
        or (content.environment_id, content.organization_id, content.run_id)
        != (scope.environment_id, scope.organization_id, scope.run_id)
        or (content.export_id, content.snapshot_id, content.step_id, content.job_id,
            content.principal_id, content.scope_id, content.scope_version)
        != (row["export_id"], row["snapshot_id"], row["step_id"], row["job_id"],
            row["principal_id"], row["scope_id"], str(row["scope_version"]))
        or export_checksum(document) != row["checksum"]
    ):
        raise ValueError("通知导出结果与原请求不一致")
    return content


class NotificationExportManifest(SimulatedManifestProvider):
    def __init__(self, application_id: UUID, manifest_id: UUID, results: ResultStore) -> None:
        admission = Admission(
            application_id, manifest_id, INPUT_REF, COMPLETION_RULE,
            (NodeDefinition(NODE, queue=QUEUE),), BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="通知导出没有源交易",
            ),
        )
        super().__init__({manifest_id: admission})
        self.results = results

    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
    ) -> Admission:
        admission = self.admissions.get(request.manifest_id)
        if (
            not connection.in_transaction() or context.action != ACTION
            or context.resource_id != context.organization_id or admission is None
            or admission.application_id != request.application_id
            or context.purpose != request.purpose
            or request.input.text or request.input.resource_ids or request.input.source_event_id
            or request.context_grant_id or request.parent_run_id or request.resumed_from_run_id
        ):
            raise PermissionError("通知导出需要当前授权与原发布")
        self.results.registry.validate_reference(INPUT_REF, request.input.variables)
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str,
    ) -> bool:
        if completion_rule_ref != COMPLETION_RULE:
            return False
        row = connection.execute(text("""
            SELECT e.* FROM personal.notification_export e
            JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
            WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
              AND e.run_id=:run_id AND e.state='Ready'
              AND s.status='Succeeded' AND s.result_ref=e.result_ref
        """), scope.parameters()).mappings().one_or_none()
        if row is None:
            return False
        verify_result(self.results, connection, scope, row)
        return True


class NotificationExports:
    def __init__(
        self, notifications: NotificationService, runs: RunService,
        application_id: UUID, manifest_id: UUID,
    ) -> None:
        if notifications.engine is not runs.engine:
            raise ValueError("通知导出与通知列表必须使用同一事务连接")
        self.notifications = notifications
        self.runs = runs
        self.application_id = application_id
        self.manifest_id = manifest_id
        metadata = MetaData(schema="personal")
        self.exports = Table("notification_export", metadata, autoload_with=runs.engine)
        self.items = Table("notification_export_item", metadata, autoload_with=runs.engine)

    def _resolve(
        self, connection: Connection, issuer: str, subject: str,
    ) -> IdentityRecord | None:
        return self.notifications.recipients.store.read_identity_in_transaction(
            connection, issuer, subject, restricted_locks=True,
        )

    def _check_scope(
        self, connection: Connection, actor: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> tuple[SessionScope, IdentityRecord] | IdentityFailure:
        if (
            actor.transport != "SESSION" or actor.session_digest is None
            or actor.principal_id != context.executor_id
            or context.executor_id != context.initiator_id
            or (context.resource_id, context.action) != (context.organization_id, ACTION)
        ):
            return IdentityFailure(403, "NOTIFICATION_EXPORT_DENIED", "通知导出需要当前员工会话")
        authority = self.notifications.recipients
        authority.lock(connection, context, context.executor_id)
        record = authority.identity.check_current(
            actor, lambda issuer, subject: self._resolve(connection, issuer, subject),
            lambda issuer, token: authority.store.is_token_revoked_in_transaction(
                connection, issuer, token,
            ),
            lambda digest: authority.store.read_session_in_transaction(
                connection, digest, restricted_locks=True,
            ),
        )
        if isinstance(record, IdentityFailure):
            return record
        scope = authority.store.read_scope_in_transaction(connection, actor.session_digest)
        if scope is None or not scope_is_current(scope, record, datetime.now(UTC)) or (
            scope.environment_id, scope.organization_id, scope.purpose
        ) != (context.environment_id, context.organization_id, context.purpose):
            return IdentityFailure(403, "NOTIFICATION_EXPORT_SCOPE_CHANGED", "通知导出范围已经变化")
        decision = authority.identity.check_authorization(record, AccessRequest(
            environment_id=context.environment_id, organization_id=context.organization_id,
            resource_id=context.organization_id, action=ACTION, purpose=context.purpose,
        ), lambda issuer, subject: self._resolve(connection, issuer, subject))
        if isinstance(decision, IdentityFailure):
            return decision
        if decision.model_copy(update={"checked_at": context.checked_at}) != context:
            return IdentityFailure(403, "NOTIFICATION_EXPORT_SCOPE_CHANGED", "通知导出授权已经变化")
        return scope, record

    def _selected(
        self, connection: Connection, actor: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> tuple[SessionScope, IdentityRecord]:
        checked = self._check_scope(connection, actor, context)
        if isinstance(checked, IdentityFailure):
            raise checked
        return checked

    def _lookup(self, context: TrustedExecutionContext):
        table = self.exports
        return select(table).where(
            table.c.environment_id == context.environment_id,
            table.c.organization_id == context.organization_id,
            table.c.principal_id == context.executor_id,
        )

    @staticmethod
    def _receipt(row: RowMapping | dict[str, Any]) -> GovernanceExportResult:
        return GovernanceExportResult.model_validate({
            "export_id": row["export_id"], "run_id": row["run_id"], "job_id": row["job_id"],
            "scope_snapshot_ref": row["snapshot_id"], "state": row["state"],
            "result_ref": str(row["result_ref"]) if row["result_ref"] is not None else None,
            "checksum": row["checksum"], "error": row["error"],
        })

    @staticmethod
    def _authority_digest(row: RowMapping | dict[str, Any], items: list[dict[str, Any]]) -> str:
        return parameter_digest(cast(dict[str, JsonValue], {
            "identity": row["authenticated_identity"], "context": row["execution_context"],
            "scope": row["session_scope"], "request_hash": row["request_hash"], "items": items,
            **{name: str(row[name]) for name in ("export_id", "run_id", "step_id", "job_id")},
        }))

    def _check_original(
        self, connection: Connection, actor: AuthenticatedIdentity,
        context: TrustedExecutionContext,
        selected: SessionScope, record: IdentityRecord, row: RowMapping,
    ) -> list[dict[str, Any]] | IdentityFailure:
        if actor.session_digest != row["session_digest"] or (
            selected.model_dump(mode="json") != row["session_scope"]
        ):
            return IdentityFailure(403, "NOTIFICATION_EXPORT_SCOPE_CHANGED", "通知导出范围已经变化")
        snapshots = connection.execute(select(self.items).where(
            self.items.c.environment_id == context.environment_id,
            self.items.c.organization_id == context.organization_id,
            self.items.c.export_id == row["export_id"],
            self.items.c.receiver_id == context.executor_id,
        )).mappings().all()
        if not row["sealed"] or row["item_count"] != len(snapshots):
            raise ValueError("通知导出快照未封存或数量不符")
        messages = self.notifications.messages
        visible = connection.execute(self.notifications.message_query(
            context, row["as_of"], None, None, None,
        ).where(messages.c.notification_id.in_(
            [snapshot["notification_id"] for snapshot in snapshots],
        )).with_for_update(read=True, of=messages)).mappings().all()
        by_id = {item["notification_id"]: item for item in visible}
        documents: list[dict[str, Any]] = []
        for snapshot in snapshots:
            current = by_id.get(snapshot["notification_id"])
            document = snapshot["document"]
            if current is None or any(str(current[name]) != str(document[name]) for name in (
                "source_kind", "source_resource_id", "source_run_id", "source_version", "event_id",
            )):
                return IdentityFailure(403, "NOTIFICATION_EXPORT_SOURCE_DENIED", "通知来源不可读取")
            is_case = current["source_kind"] == "CASE"
            decision = self.notifications.recipients.identity.check_authorization(
                record, AccessRequest(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    resource_id=current["source_resource_id" if is_case else "source_run_id"],
                    action="case.read" if is_case else "run.read", purpose=context.purpose,
                ), lambda issuer, subject: self._resolve(connection, issuer, subject),
            )
            if isinstance(decision, IdentityFailure):
                return decision
            documents.append({"notification_id": str(snapshot["notification_id"]),
                              "version": str(snapshot["version"]), "document": document})
        documents.sort(key=lambda item: (item["document"]["created_at"], item["notification_id"]),
                       reverse=True)
        if self._authority_digest(row, documents) != row["authority_hash"]:
            raise ValueError("通知导出原授权摘要不一致")
        return documents

    def _audit(
        self, connection: Connection, context: TrustedExecutionContext,
        row: RowMapping | dict[str, Any], operation: str,
    ) -> None:
        policy = self.notifications.retention.current(context)
        now = datetime.now(UTC)
        if not policy.valid_from <= now < policy.valid_until or not policy.source_ref.strip() or (
            policy.environment_id, policy.organization_id
        ) != (context.environment_id, context.organization_id):
            raise IdentityFailure(
                403, "NOTIFICATION_EXPORT_POLICY_DENIED", "通知导出保留政策不可用",
            )
        self.notifications.audit.append(connection, context, AuditEventDraft(
            event_id=uuid4(), resource_id=row["export_id"], event_type=operation,
            run_id=row["run_id"], step_id=row["step_id"], trace_id=None, span_id=None,
            parent_span_id=None, occurred_at=now,
            object_ref=f"urn:senly:notification-export:{row['export_id']}",
            object_version="1", outcome=Outcome.Succeeded,
            evidence_refs=[EvidenceRef(root=policy.source_ref)],
            retention_policy_id=policy.retention_policy_id,
            correction_of=None, correction_reason=None, integrity_state=IntegrityState.Complete,
        ))

    def create(
        self, actor: AuthenticatedIdentity, context: TrustedExecutionContext,
        body: NotificationExportInput, key: str,
    ) -> GovernanceExportResult:
        schemas = self.notifications.audit.schemas
        prefix = "urn:senly:lld:personal:1.0.0#/$defs/"
        schemas.validate_reference(prefix + "NotificationExportRequestKey", key)
        payload = body.model_dump(mode="json", exclude_unset=True)
        schemas.validate_reference(prefix + "NotificationExportInput", payload)
        filters = payload["filters"]
        with self.runs.engine.begin() as connection:
            selected, record = self._selected(connection, actor, context)
            if (body.purpose, body.expected_scope_version) != (
                selected.purpose, selected.scope_version,
            ):
                raise IdentityFailure(
                    409, "NOTIFICATION_EXPORT_SCOPE_CHANGED", "通知导出范围已经变化",
                )
            request_hash = parameter_digest(cast(dict[str, JsonValue], payload))
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {
                "key": f"notification-export:{context.executor_id}:{selected.scope_id}:{key}",
            })
            prior = connection.execute(self._lookup(context).where(
                self.exports.c.scope_id == selected.scope_id,
                self.exports.c.scope_version == int(selected.scope_version),
                self.exports.c.request_key == key,
            )).mappings().one_or_none()
            if prior is not None:
                if prior["request_hash"] != request_hash:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "通知导出原请求参数不同")
                original = self._check_original(connection, actor, context, selected, record, prior)
                if isinstance(original, IdentityFailure):
                    raise original
                return self._receipt(prior)
            as_of = connection.execute(select(func.statement_timestamp())).scalar_one()
            messages = self.notifications.messages
            rows = connection.execute(self.notifications.message_query(
                context, as_of, filters.get("channel"), filters.get("read_state"),
                filters.get("search"), filters.get("delivery_status"),
            ).order_by(messages.c.created_at.desc(), messages.c.notification_id.desc())
                .with_for_update(read=True, of=messages)).mappings().all()
            documents: list[dict[str, Any]] = [{
                "notification_id": str(row["notification_id"]), "version": str(row["version"]),
                "document": self.notifications.message_view(connection, context, row).model_dump(
                    mode="json",
                ),
            } for row in rows]
            export_id = uuid4()
            policy = self.notifications.retention.current(context)
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection, context, CreateRunRequest(
                    application_id=self.application_id, manifest_id=self.manifest_id,
                    input=RunInput3(
                        text="", resource_ids=[], variables={"export_id": str(export_id)},
                    ),
                    purpose=context.purpose,
                    deadline_at=min(selected.expires_at, policy.valid_until),
                ), f"notification-export:{export_id}", QUEUE, NODE,
            )
            scope = RunScope(context.environment_id, context.organization_id, run.run_id)
            step_id = connection.execute(text("""
                SELECT step_id FROM runtime.job WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND job_id=:job
            """), {**scope.parameters(), "job": job_id}).scalar_one()
            values = {
                **scope.parameters(), "export_id": export_id, "snapshot_id": uuid4(),
                "step_id": step_id, "job_id": job_id, "principal_id": context.executor_id,
                "scope_id": selected.scope_id, "session_digest": actor.session_digest,
                "scope_version": int(selected.scope_version),
                "policy_version": int(selected.policy_version), "request_key": key,
                "request_hash": request_hash, "purpose": context.purpose, "as_of": as_of,
                "created_at": datetime.now(UTC), "filters": filters,
                "session_scope": selected.model_dump(mode="json"),
                "authenticated_identity": actor.model_dump(mode="json"),
                "execution_context": context.model_dump(mode="json"),
                "item_count": len(documents), "state": "Pending",
                "result_ref": None, "checksum": None, "error": None,
            }
            values["authority_hash"] = self._authority_digest(values, documents)
            connection.execute(insert(self.exports).values(**{**values, "error": null()}))
            if documents:
                connection.execute(insert(self.items), [{
                    "environment_id": scope.environment_id,
                    "organization_id": scope.organization_id,
                    "export_id": export_id, "receiver_id": context.executor_id,
                    "notification_id": UUID(item["notification_id"]),
                    "version": int(item["version"]),
                    "document": item["document"],
                } for item in documents])
            self._update(connection, scope, export_id, sealed=True)
            self._audit(connection, context, values, "notification.export.create")
            return self._receipt(values)

    def _update(
        self, connection: Connection, scope: RunScope, export_id: UUID, **values: Any,
    ) -> None:
        connection.execute(update(self.exports).where(
            self.exports.c.environment_id == scope.environment_id,
            self.exports.c.organization_id == scope.organization_id,
            self.exports.c.run_id == scope.run_id, self.exports.c.export_id == export_id,
            self.exports.c.state == "Pending",
        ).values(**values).returning(self.exports.c.export_id)).scalar_one()

    def run_once(self, environment_id: UUID, organization_id: UUID, owner: UUID) -> bool:
        with self.runs.engine.begin() as connection:
            partition = RunScope(environment_id, organization_id, owner)
            set_scope(connection, partition)
            row = connection.execute(text("""
                SELECT e.*,r.status AS run_status,r.version AS run_version,
                       r.deadline_at<=statement_timestamp() AS expired
                FROM personal.notification_export e
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
                  AND e.sealed AND e.state='Pending'
                  AND (r.status<>'Running' OR r.deadline_at<=statement_timestamp()
                       OR (j.status='Ready' AND j.available_at<=statement_timestamp())
                       OR (j.status='Leased' AND j.lease_until<=statement_timestamp()))
                ORDER BY e.created_at,e.export_id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
            """), partition.parameters()).mappings().one_or_none()
            if row is None:
                return False
            scope = RunScope(environment_id, organization_id, row["run_id"])
            if row["run_status"] != "Running" or row["expired"]:
                if row["run_status"] == "Running":
                    self.runs.expire_in_transaction(connection, scope, row["run_version"])
                failure = IdentityFailure(
                    409, "NOTIFICATION_EXPORT_STOPPED", "通知导出原任务已经终止",
                )
                self._fail(connection, scope, row, failure)
                return True
            lease = self.runs.claim_step(scope, QUEUE, owner, 60, connection=connection,
                                         job_id=row["job_id"])
            if lease is None:
                return False
            actor = AuthenticatedIdentity.model_validate(row["authenticated_identity"])
            context = TrustedExecutionContext.model_validate(row["execution_context"])
            checked = self._check_scope(connection, actor, context)
            documents = checked if isinstance(checked, IdentityFailure) else self._check_original(
                connection, actor, context, *checked, row,
            )
            if isinstance(documents, IdentityFailure):
                error = self._fail(connection, scope, row, documents)
                self.runs.fail_step_in_transaction(connection, lease, lease.run_version, error)
                return True
            document = NotificationExportContent.model_validate({
                "schema_version": "1.0.0", "scope_version": str(row["scope_version"]),
                "generated_at": datetime.now(UTC), "items": documents,
                **{name: row[name] for name in (
                    "environment_id", "organization_id", "export_id", "snapshot_id", "run_id",
                    "step_id", "job_id", "principal_id", "scope_id", "as_of", "filters", "purpose",
                )},
            }).model_dump(mode="json", exclude_unset=True)
            result_ref = uuid4()
            self.runs.results.save(
                connection, scope, result_ref=result_ref, resource_type="step_output",
                object_id=row["step_id"], version=1, schema_id=RESULT_REF,
                schema_version="1.0.0", content=document,
            )
            self._update(connection, scope, row["export_id"], state="Ready", result_ref=result_ref,
                         checksum=export_checksum(document))
            self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
            return True

    def _fail(
        self, connection: Connection, scope: RunScope, row: RowMapping, failure: IdentityFailure,
    ) -> ErrorEnvelope:
        error = ErrorEnvelope(code=failure.code, request_id=uuid4(), message=failure.message,
                              recovery_action=failure.recovery_action, retryable=False,
                              related_refs=[str(row["export_id"])])
        self._update(connection, scope, row["export_id"], state="Failed",
                     error=error.model_dump(mode="json"))
        return error

    def read(
        self, actor: AuthenticatedIdentity, context: TrustedExecutionContext, *,
        export_id: UUID | None = None, request_key: str | None = None, download: bool = False,
    ) -> GovernanceExportResult | NotificationExportContent:
        if (export_id is None) == (request_key is None) or (download and export_id is None):
            raise ValueError("通知导出读取需要有效原请求标识")
        with self.runs.engine.begin() as connection:
            selected, record = self._selected(connection, actor, context)
            query = self._lookup(context)
            if export_id is None:
                query = query.where(self.exports.c.request_key == request_key,
                                    self.exports.c.scope_id == selected.scope_id,
                                    self.exports.c.scope_version == int(selected.scope_version))
            else:
                query = query.where(self.exports.c.export_id == export_id)
            row = connection.execute(query).mappings().one_or_none()
            if row is None:
                raise IdentityFailure(
                    404, "NOTIFICATION_EXPORT_UNAVAILABLE", "当前范围没有对应导出",
                )
            documents = self._check_original(connection, actor, context, selected, record, row)
            if isinstance(documents, IdentityFailure):
                raise documents
            if not download:
                return self._receipt(row)
            if row["state"] != "Ready":
                raise IdentityFailure(409, "NOTIFICATION_EXPORT_NOT_READY", "通知导出尚未就绪")
            scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            result = verify_result(self.runs.results, connection, scope, row)
            self._audit(connection, context, row, "notification.export.download")
            return result


def install_notification_exports(
    app: FastAPI, service: NotificationExports, authorize: Authorize, organization_id: UUID,
) -> None:
    @app.post("/api/v1/notifications/export", status_code=202, operation_id="exportNotifications",
              response_model=GovernanceExportResult)
    def create_export(
        request: Request, body: NotificationExportInput, credentials: Credentials,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> GovernanceExportResult:
        actor, context = authorize(request, organization_id, ACTION, credentials)
        return service.create(actor, context, body, key)

    @app.get("/api/v1/notifications/export", operation_id="readNotificationExportRequest",
             response_model=GovernanceExportResult)
    def request_export(
        request: Request, credentials: Credentials,
        request_key: Annotated[str, Query(min_length=1, max_length=128, pattern=r"\S")],
    ) -> GovernanceExportResult | NotificationExportContent:
        if list(request.query_params.keys()) != ["request_key"] or len(
            request.query_params.getlist("request_key"),
        ) != 1:
            raise IdentityFailure(422, "NOTIFICATION_EXPORT_QUERY_INVALID", "导出请求查询字段无效")
        actor, context = authorize(request, organization_id, ACTION, credentials)
        return service.read(actor, context, request_key=request_key)

    @app.get("/api/v1/notifications/export/{export_id}", operation_id="readNotificationExport",
             response_model=GovernanceExportResult)
    def status_export(
        request: Request, export_id: UUID, credentials: Credentials,
    ) -> GovernanceExportResult | NotificationExportContent:
        actor, context = authorize(request, organization_id, ACTION, credentials)
        return service.read(actor, context, export_id=export_id)

    @app.get("/api/v1/notifications/export/{export_id}/content", response_model_exclude_unset=True,
             operation_id="readNotificationExportContent", response_model=NotificationExportContent)
    def download_export(
        request: Request, export_id: UUID, credentials: Credentials, response: Response,
    ) -> GovernanceExportResult | NotificationExportContent:
        actor, context = authorize(request, organization_id, ACTION, credentials)
        response.headers["Cache-Control"] = "no-store"
        return service.read(actor, context, export_id=export_id, download=True)
