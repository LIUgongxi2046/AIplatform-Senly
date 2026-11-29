from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid5

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import SessionScope
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, IdentityRecord, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService

from .admission import SCHEMA_DEBUG_NODE, SCHEMA_DEBUG_REPORT
from .authority import RuntimeSourceAccess, RuntimeSourceResult
from .results import RunScope, set_scope
from .service import RunService

type PublishedOperation = Literal[
    "run.read", "run.cancel", "wait.decide", "result.read", "application.run",
]


@dataclass(frozen=True)
class PublishedSubject:
    identity: IdentityService
    store: PostgresIdentityStore
    actor: IdentityRecord
    scope: SessionScope


_RELATED_RUNS = """
    SELECT r.run_id,r.application_id,r.initiator_id,
      (i.document->'scope'->>'membership_id'=:membership
       AND i.document->'scope'->>'position_id'=:position) AS original_position,
      r.input->>'source_event_id' AS source_event_id,
      (SELECT e.source_system_id FROM runtime.trigger_event e
       WHERE (e.environment_id,e.organization_id)=(r.environment_id,r.organization_id)
         AND e.event_id=CAST(r.input->>'source_event_id' AS uuid)
         AND e.trigger_id=CAST(r.admission->'trigger'->>'trigger_id' AS uuid)
         AND e.trigger_revision=r.admission->'trigger'->>'revision'
         AND e.source_system_id=CAST(r.admission->'trigger'->>'source_system_id' AS uuid)
         AND e.document->>'manifest_id'=r.manifest_id::text
         AND e.document->>'initiator_id'=r.initiator_id::text
         AND (e.run_id=r.run_id AND i.document->'authentication'->>'transport'='BEARER'
           OR EXISTS (SELECT 1 FROM runtime.command c
             WHERE (c.environment_id,c.organization_id,c.run_id)
                 =(r.environment_id,r.organization_id,r.resumed_from_run_id)
               AND c.operation_id='continueRun' AND c.result->>'run_id'=r.run_id::text
               AND c.result->>'trigger_event_id'=e.event_id::text
               AND c.result->>'trigger_event_run_id'=e.run_id::text))) AS trigger_source,
      EXISTS (
        SELECT 1 FROM runtime.wait w
        WHERE (w.environment_id,w.organization_id,w.run_id)
            =(r.environment_id,r.organization_id,r.run_id)
          AND w.kind='HUMAN'
          AND w.document->>'wake_condition_ref'='workflow-debug-review'
          AND w.document->>'responsible_principal_id'=:principal
      ) AS assigned
    FROM runtime.run r JOIN runtime.workflow_model_identity i
        USING(environment_id,organization_id,run_id)
    WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
      AND r.purpose=:purpose AND r.admission ? 'published_workflow'
"""

_DEBUG_RUNS = """
    SELECT r.run_id,r.application_id,r.admission->>'project_id' AS project_id,
           r.admission->'schema_debug'->'workflow' AS workflow,
           i.document->'scope'->>'membership_id' AS membership_id,
           i.document->'scope'->>'position_id' AS position_id
    FROM runtime.run r LEFT JOIN runtime.workflow_model_identity i
        USING(environment_id,organization_id,run_id)
    WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
      AND r.purpose=:purpose AND r.initiator_id::text=:principal
      AND r.executor_id::text=:principal AND r.admission ? 'schema_debug'
"""


class PublishedRunAuthority:
    def __init__(self, runs: RunService) -> None:
        self.runs = runs

    @staticmethod
    def _has_admission(
        connection: Connection, hint: TrustedExecutionContext, run_id: UUID,
        kind: Literal["schema_debug", "published_workflow"],
    ) -> bool:
        scope = RunScope(hint.environment_id, hint.organization_id, run_id)
        set_scope(connection, scope)
        return bool(connection.scalar(text("""
            SELECT admission ? CAST(:kind AS text) FROM runtime.run
            WHERE environment_id=:environment_id AND organization_id=:organization_id AND run_id=:run_id
        """), {**scope.parameters(), "kind": kind}))

    def submitted_run(
        self, connection: Connection, request: Request, application_id: UUID,
        manifest_id: UUID, submission_id: UUID,
    ) -> UUID | None:
        subject = self._subject(connection, request)
        if subject is None:
            raise PermissionError("读取任务进度需要有效的员工岗位")
        row = connection.execute(text(_RELATED_RUNS + """
            AND r.application_id=:application AND r.manifest_id=:manifest
            AND r.client_key=:submission AND r.initiator_id::text=:principal
            AND r.executor_id::text=:principal
        """), {**self._parameters(subject), "application": application_id,
               "manifest": manifest_id, "submission": str(submission_id)}).mappings().one_or_none()
        if row is None:
            return None
        if not row["original_position"] or self._authorize(
            connection, subject, row, "application.run",
        ) is None:
            raise PermissionError("当前岗位缺少原应用执行权限")
        return row["run_id"]

    @staticmethod
    def _subject(connection: Connection, request: Request) -> PublishedSubject | None:
        if request.headers.get("Authorization") or not request.cookies.get("senly_session"):
            return None
        identity: IdentityService = request.app.state.identity_service
        store = identity.store
        if not isinstance(store, PostgresIdentityStore):
            return None
        authenticated = identity.authenticate(request, None)
        if authenticated.transport != "SESSION" or authenticated.session_digest is None:
            return None
        connection.execute(text("SELECT set_config('senly.environment_id',:environment,true)"), {
            "environment": str(identity.settings.environment_id),
        })
        actor = identity.validate_current(
            authenticated,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True,
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True,
            ),
        )
        scope = store.read_scope_in_transaction(connection, authenticated.session_digest)
        if scope is None or not scope_is_current(scope, actor, datetime.now(UTC)):
            return None
        set_scope(connection, RunScope(scope.environment_id, scope.organization_id, UUID(int=0)))
        return PublishedSubject(identity, store, actor, scope)

    @staticmethod
    def _parameters(subject: PublishedSubject) -> dict[str, UUID | str]:
        selected = subject.scope
        return {
            "environment_id": selected.environment_id, "organization_id": selected.organization_id,
            "purpose": selected.purpose, "principal": str(subject.actor.principal.principal_id),
            "membership": str(selected.membership_id), "position": str(selected.position_id),
        }

    def _binding(
        self, connection: Connection, subject: PublishedSubject, resource_id: UUID,
        action: PublishedOperation,
    ) -> RowMapping | None:
        if action in {"run.read", "run.cancel"}:
            condition = "AND r.run_id=:resource_id"
        elif action == "wait.decide":
            condition = """
              AND EXISTS (SELECT 1 FROM runtime.wait w
                WHERE (w.environment_id,w.organization_id,w.run_id)
                    =(r.environment_id,r.organization_id,r.run_id)
                  AND w.wait_id=:resource_id AND w.kind='HUMAN'
                  AND w.document->>'wake_condition_ref'='workflow-debug-review'
                  AND w.document->>'responsible_principal_id'=:principal)
            """
        else:
            condition = """
              AND r.status='Succeeded' AND EXISTS (SELECT 1 FROM runtime.result o
                JOIN runtime.step s USING(environment_id,organization_id,run_id)
                WHERE (o.environment_id,o.organization_id,o.run_id)
                    =(r.environment_id,r.organization_id,r.run_id)
                  AND o.result_ref=:resource_id AND o.schema_id=:schema
                  AND o.resource_type='step_output' AND s.step_id=o.object_id
                  AND s.status='Succeeded' AND s.result_ref=o.result_ref)
            """
        row = connection.execute(text(_RELATED_RUNS + condition), {
            **self._parameters(subject), "resource_id": resource_id, "schema": SCHEMA_DEBUG_REPORT,
        }).mappings().one_or_none()
        if action == "result.read" and row is not None and (
            uuid5(row["run_id"], SCHEMA_DEBUG_NODE) != resource_id
        ):
            return None
        return row

    @staticmethod
    def _authorize(
        connection: Connection, subject: PublishedSubject, row: RowMapping,
        action: PublishedOperation,
    ) -> TrustedExecutionContext | None:
        principal = subject.actor.principal.principal_id
        owns_run = row["initiator_id"] == principal and (
            row["original_position"] or row["trigger_source"] is not None
        )
        assigned_read = action != "run.cancel" and row["assigned"]
        if action != "wait.decide" and not (owns_run or assigned_read):
            return None
        scope = subject.scope

        def current(resource: UUID, operation: str) -> TrustedExecutionContext | IdentityFailure:
            return subject.identity.check_authorization(subject.actor, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=resource, action=operation, purpose=scope.purpose,
            ), lambda issuer, name: subject.store.read_identity_in_transaction(
                connection, issuer, name, restricted_locks=True,
            ))

        authority = current(row["application_id"], action)
        if isinstance(authority, IdentityFailure):
            return None
        if row["source_event_id"] is not None and (
            row["trigger_source"] is None
            or isinstance(current(row["trigger_source"], "source_event.read"), IdentityFailure)
        ):
            return None
        return authority

    def _access(
        self, connection: Connection, request: Request, resource_id: UUID,
        action: PublishedOperation,
    ) -> RuntimeSourceAccess | None:
        subject = self._subject(connection, request)
        if subject is None:
            return None
        row = self._binding(connection, subject, resource_id, action)
        if row is None:
            return None
        authority = self._authorize(connection, subject, row, action)
        if authority is None:
            return None
        run_id = row["run_id"]
        if action == "result.read" and self._authorize(
            connection, subject, row, "run.read",
        ) is None:
            return None

        def revalidate(current: Connection) -> None:
            selected = self._subject(current, request)
            if selected is None or selected.scope != subject.scope:
                raise PermissionError("原任务的岗位授权已经变化")
            binding = self._binding(current, selected, resource_id, action)
            if binding is None or binding["run_id"] != run_id:
                raise PermissionError("原任务的发布关联已经变化")
            granted = self._authorize(current, selected, binding, action)
            if granted is None or granted.model_copy(update={
                "checked_at": authority.checked_at,
            }) != authority:
                raise PermissionError("当前应用操作权限已经变化")
            if action == "result.read" and self._authorize(
                current, selected, binding, "run.read",
            ) is None:
                raise PermissionError("当前人员缺少原任务读取权限")

        target = resource_id if action == "wait.decide" else run_id
        operation = "run.read" if action == "result.read" else action
        return RuntimeSourceAccess(
            authority.model_copy(update={"resource_id": target, "action": operation}), revalidate,
        )

    def authorize(
        self, request: Request, run_id: UUID, action: str,
        *, scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceAccess | None:
        if action != "run.read" and action != "run.cancel":
            return None
        with self.runs.engine.begin() as connection:
            if scope_hint and not self._has_admission(connection, scope_hint, run_id, "published_workflow"):
                return None
            access = self._access(connection, request, run_id, action)
            if access is not None and action == "run.cancel":
                identity: IdentityService = request.app.state.identity_service
                identity.verify_cookie_write(request, identity.authenticate(request, None))
            return access

    def authorize_wait(self, request: Request, wait_id: UUID) -> RuntimeSourceAccess | None:
        with self.runs.engine.begin() as connection:
            return self._access(connection, request, wait_id, "wait.decide")

    @staticmethod
    def _authorize_debug(
        connection: Connection, subject: PublishedSubject, binding: RowMapping, action: str,
    ) -> TrustedExecutionContext | None:
        selected = subject.scope
        if binding.membership_id is not None and (
            binding.membership_id, binding.position_id,
        ) != (str(selected.membership_id), str(selected.position_id)):
            return None

        def check(resource_id: UUID, action: str) -> TrustedExecutionContext | IdentityFailure:
            return subject.identity.check_authorization(subject.actor, AccessRequest(
                environment_id=selected.environment_id, organization_id=selected.organization_id,
                purpose=selected.purpose, resource_id=resource_id, action=action,
            ), lambda issuer, name: subject.store.read_identity_in_transaction(
                connection, issuer, name, restricted_locks=True,
            ))

        workflow = binding.workflow
        authority = check(binding.application_id, "application.debug")
        if isinstance(authority, IdentityFailure):
            return None
        if action == "run.cancel" and (workflow is None or isinstance(
            check(binding.application_id, "run.cancel"), IdentityFailure,
        )):
            return None
        sources = [(binding.application_id, "application.read"),
                   (UUID(binding.project_id), "project.read")]
        if workflow is not None:
            sources.extend((UUID(workflow[field]), "asset_content.read") for field in (
                "input_schema_ref", "output_schema_ref", "shared_content_ref",
            ) if workflow.get(field) is not None)
            if workflow.get("shared_content_ref") is not None:
                sources.append((UUID(workflow["revision_ref"]), "asset_revision.read"))
        if any(isinstance(check(resource, permission), IdentityFailure)
               for resource, permission in sources):
            return None
        return authority

    def debug_access(
        self, request: Request, run_id: UUID, action: str, *, scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceAccess | None:
        def current(
            connection: Connection, subject: PublishedSubject,
        ) -> TrustedExecutionContext | None:
            binding = connection.execute(text(_DEBUG_RUNS + " AND r.run_id=:run"), {
                **self._parameters(subject), "run": run_id,
            }).mappings().one_or_none()
            return (self._authorize_debug(connection, subject, binding, action)
                    if binding is not None else None)

        with self.runs.engine.begin() as connection:
            if scope_hint and not self._has_admission(connection, scope_hint, run_id, "schema_debug"):
                return None
            subject = self._subject(connection, request)
            authority = current(connection, subject) if subject is not None else None
            if subject is None or authority is None:
                return None
            if action == "run.cancel":
                identity = subject.identity
                identity.verify_cookie_write(request, identity.authenticate(request, None))

        def revalidate(connection: Connection) -> None:
            selected = self._subject(connection, request)
            if selected is None or selected.scope != subject.scope:
                raise PermissionError("原调试岗位授权已经变化")
            checked = current(connection, selected)
            if checked is None or checked.model_copy(update={
                "checked_at": authority.checked_at,
            }) != authority:
                raise PermissionError("原调试或资料读取授权已经变化")

        return RuntimeSourceAccess(authority.model_copy(update={
            "resource_id": run_id, "action": action,
        }), revalidate)

    def list_debug_runs(
        self, request: Request,
    ) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        with self.runs.engine.begin() as connection:
            subject = self._subject(connection, request)
            if subject is None:
                return None, []
            rows = connection.execute(text(_DEBUG_RUNS), self._parameters(subject)).mappings()
            context = None
            visible: list[UUID] = []
            for row in rows:
                authority = self._authorize_debug(connection, subject, row, "run.read")
                if authority is not None:
                    visible.append(row.run_id)
                    if context is None:
                        context = authority.model_copy(update={
                            "resource_id": row.run_id, "action": "run.read",
                        })
            return context, visible

    def result_access(
        self, request: Request, connection: Connection, result_ref: UUID,
        *, scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceResult | None:
        access = self._access(connection, request, result_ref, "result.read")
        if access is None:
            return None
        context = access.context
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        return RuntimeSourceResult(access, self.runs.results.read(connection, scope, result_ref))

    def list_runs(self, request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        with self.runs.engine.begin() as connection:
            subject = self._subject(connection, request)
            if subject is None:
                return None, []
            rows = connection.execute(text(f"""
                WITH related AS ({_RELATED_RUNS})
                SELECT * FROM related WHERE initiator_id::text=:principal OR assigned
            """), self._parameters(subject)).mappings()
            context = None
            visible: list[UUID] = []
            for row in rows:
                current = self._authorize(connection, subject, row, "run.read")
                if current is not None:
                    visible.append(row["run_id"])
                    if context is None:
                        context = current.model_copy(update={"resource_id": row["run_id"]})
            return context, visible
