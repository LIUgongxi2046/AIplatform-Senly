from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from senly.assets.revisions import AssetService
from senly.contracts.catalog_models import ApplicationInferencePolicy, AssetContentView
from senly.contracts.models import CreateRunRequest, RunState, RunView
from senly.contracts.runtime_models import WaitResult
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.quality.evaluation import EvaluationService
from senly.runtime.admission import PUBLISHED_WORKFLOW_QUEUE
from senly.runtime.errors import IdempotencyConflict
from senly.runtime.results import RunScope, set_scope
from senly.runtime.schema_debug import (
    SchemaDebug,
    WorkflowModelContinuation,
    WorkflowModelExecution,
    WorkflowModelIdentity,
    WorkflowResumeProof,
)
from senly.runtime.service import PublishedContinuation, request_digest
from senly.runtime.trigger_events import (
    TriggerPublication,
    authenticated_trigger_event,
    read_run_trigger_event,
)
from senly.runtime.workflow_authority import check_workflow_authority, original_asset_authorizer
from senly.runtime.workflow_debug import WorkflowDebugPlan
from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from .releases import verify_release_dependencies


class PublishedWorkflowRuns:
    def __init__(self, executor: SchemaDebug, assets: AssetService) -> None:
        self.executor = executor
        self.evaluations = EvaluationService(executor.runtime, assets, timedelta(hours=1))

    def submit_if_catalog_release(
        self, context: TrustedExecutionContext, request: CreateRunRequest, key: str,
        revalidate: Callable[[Connection], None],
        read_origin: Callable[[Connection], WorkflowModelIdentity],
    ) -> RunView | None:
        runtime = self.executor.runtime
        scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
        values = {
            **scope.parameters(), "application_id": request.application_id,
            "manifest": request.manifest_id, "purpose": context.purpose,
            "initiator": context.initiator_id, "key": key,
        }
        lock = f"workflow-run:{scope.environment_id}:{scope.organization_id}:"
        lock += f"{context.initiator_id}:{request.application_id}:{key}"
        serialize = text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))")
        model_context: TrustedExecutionContext | None = None
        with runtime.engine.begin() as connection:
            set_scope(connection, scope)
            catalog_release = connection.scalar(text("""
                SELECT EXISTS(SELECT 1 FROM catalog.release_manifest
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND manifest_id=:manifest)
            """), values)
            if not catalog_release:
                return None
            revalidate(connection)
            connection.execute(serialize, {"key": lock})
            previous = connection.execute(text("""
                SELECT run_id,request_hash,executor_id FROM runtime.run
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND application_id=:application_id AND initiator_id=:initiator AND client_key=:key
            """), values).one_or_none()
            if previous is not None and previous.request_hash != request_digest(
                request.model_dump(mode="json"),
            ):
                raise IdempotencyConflict("原发布任务对应不同运行输入")
            (release, plan, source, output), authorities = self.capture_release(
                connection, context, request, replay=previous is not None,
            )
            if plan.model_node_ids:
                policy = ApplicationInferencePolicy.model_validate(
                    release["definition"]["inference_policy"]
                )
                model_context = self.evaluations.assets.authorize(
                    connection, context, policy.primary_model.resource_id, "model.call",
                )
            origin: WorkflowModelIdentity | None = None
            if previous is not None:
                if previous.executor_id != context.executor_id:
                    raise PermissionError("原发布任务超出当前执行主体")
                original = RunScope(scope.environment_id, scope.organization_id, previous.run_id)
                run = runtime.stream.snapshot(connection, original).run
            else:
                origin = read_origin(connection)
                run = self.executor.schedule_published_workflow(
                    connection, context, request, key, release["project_id"], plan, source, output,
                    authorities=authorities, origin=origin,
                    release_definition=release["definition"],
                )
        if plan.review_node_id is not None or run.execution_state is not RunState.Running:
            return run

        original = RunScope(scope.environment_id, scope.organization_id, run.run_id)
        execution: WorkflowModelExecution | None = None
        with runtime.engine.begin() as connection:
            set_scope(connection, original)
            revalidate(connection)
            connection.execute(serialize, {"key": lock})
            release, plan, source, output = self.load_release(
                connection, context, request, replay=True,
            )
            lease_seconds = 30
            if plan.model_node_ids:
                if origin is None:
                    origin = read_origin(connection)
                policy = ApplicationInferencePolicy.model_validate(
                    release["definition"]["inference_policy"]
                )
                lease_seconds = max(30, policy.timeout_seconds + 5)
                if model_context is None:
                    model_context = self.evaluations.assets.authorize(
                        connection, context, policy.primary_model.resource_id, "model.call",
                    )
                else:
                    self.evaluations.assets.authorize(
                        connection, context, policy.primary_model.resource_id, "model.call",
                    )
                attribution = self.executor._model_attribution(
                    original, str(release["revision"]), model_context, origin,
                )
                if attribution.captured_at > run.created_at:
                    attribution = attribution.model_copy(update={"captured_at": run.created_at})
                budget_scope_id = UUID(str(release["definition"]["budget_scope_id"]))
                execution = WorkflowModelExecution(
                    request.application_id,
                    policy,
                    budget_scope_id,
                    request.manifest_id,
                    request.deadline_at,
                    attribution,
                    {},
                    {},
                )
            run, work, report = self.executor.start_published_work(
                connection, original, request, plan, source,
                output, release["checksum"], lease_seconds=lease_seconds,
            )
        if work is not None:
            def revalidate_bool(conn: Connection) -> bool:
                revalidate(conn)
                return True

            binding = (
                self.executor.bind_model_identity(origin.authentication)
                if self.executor.bind_model_identity is not None and origin is not None
                else nullcontext()
            )
            with binding:
                self.executor.complete_models(
                    WorkflowModelContinuation(
                        work, execution, plan, report, request.input.variables, source, output,
                    ),
                    model_context or context,
                    run.run_id,
                    revalidate_bool,
                    actor_context=context,
                    queue=PUBLISHED_WORKFLOW_QUEUE,
                )
            with runtime.engine.begin() as connection:
                set_scope(connection, original)
                run = runtime.stream.snapshot(connection, original).run
        return run

    def capture_release(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        *, replay: bool, additional: tuple[TrustedExecutionContext, ...] = (),
    ) -> tuple[
        tuple[RowMapping, WorkflowDebugPlan, AssetContentView, AssetContentView],
        tuple[TrustedExecutionContext, ...],
    ]:
        grants = {(item.resource_id, item.action): item for item in (context, *additional)}
        assets = self.evaluations.assets

        def capture(
            transaction: Connection, actor: TrustedExecutionContext, resource: UUID, action: str,
        ) -> TrustedExecutionContext:
            authority = assets.authorize(transaction, actor, resource, action)
            grants[(resource, action)] = authority
            return authority

        admission = PublishedWorkflowRuns(self.executor, AssetService(
            assets.engine, assets.schemas, capture, kind_schemas=assets.kind_schemas,
        ))
        resolved = admission.load_release(connection, context, request, replay=replay)
        return resolved, tuple(grants.values())

    def prepare_continuation(
        self, connection: Connection, context: TrustedExecutionContext, original: dict[str, Any],
        request: CreateRunRequest, authorities: tuple[TrustedExecutionContext, ...],
        origin: WorkflowModelIdentity,
    ) -> PublishedContinuation:
        published = original["admission"]["published_workflow"]
        fixed = published["workflow"]
        if original["resumed_from_run_id"] is not None:
            previous = WorkflowResumeProof.model_validate(fixed["resume"])
            held = {(item.resource_id, item.action) for item in authorities}
            authorities += tuple(
                self.evaluations.assets.authorize(
                    connection, context, item.resource_id, item.action,
                )
                for item in previous.authorities
                if item.action == "run.read" and (item.resource_id, item.action) not in held
            )
        (release, plan, source, output), grants = self.capture_release(
            connection, context, request, replay=True, additional=authorities,
        )
        if (
            published["application_revision"], fixed["revision_ref"], fixed["checksum"],
            fixed["input_schema_ref"], fixed["input_schema_checksum"],
            fixed["output_schema_ref"], fixed["output_schema_checksum"],
        ) != (
            str(release["revision"]), str(plan.revision_ref), plan.checksum,
            str(source.content_id), source.checksum, str(output.content_id), output.checksum,
        ):
            raise PermissionError("续接工作流与原运行的固定发布不一致")
        shared = str(plan.shared_content_ref) if plan.shared_content_ref else None
        if "shared_content_ref" in fixed and fixed["shared_content_ref"] != shared:
            raise PermissionError("续接工作流与原运行的共享内容不一致")
        resume = WorkflowResumeProof(
            graph=plan.source, input_asset=source, output_asset=output, authorities=grants,
        ).model_dump(mode="json", exclude_unset=True)

        def store_origin(transaction: Connection, scope: RunScope) -> None:
            self.executor.store_workflow_identity(transaction, scope, origin)

        return PublishedContinuation(resume, shared, store_origin)

    @classmethod
    def submit_triggered(
        cls, workflow: SchemaDebug, identity: IdentityService, connection: Connection,
        context: TrustedExecutionContext, executor: AuthenticatedIdentity,
        trigger: TriggerPublication, request: CreateRunRequest, *, replay: bool = False,
        validate_release: Callable[[RowMapping, WorkflowDebugPlan], None] | None = None,
    ) -> RunView:
        runtime = workflow.runtime
        store = identity.store
        if not isinstance(store, PostgresIdentityStore):
            raise ValueError("发布触发工作流需要持久身份授权")
        authorities = {(context.resource_id, context.action): context}
        record = identity.read_current(executor)

        def capture(
            transaction: Connection, actor: TrustedExecutionContext, resource: UUID, action: str,
        ) -> TrustedExecutionContext:
            authority = identity.authorize_record(record, AccessRequest(
                environment_id=actor.environment_id, organization_id=actor.organization_id,
                resource_id=resource, action=action, purpose=actor.purpose,
                delegation_id=actor.delegation_id,
            ), lambda issuer, subject: store.read_identity_in_transaction(
                transaction, issuer, subject, restricted_locks=True,
            ))
            require_current_authorization(
                transaction, store, identity, authority, resource, action,
                restricted_locks=True, authenticated_identity=executor,
            )
            authorities[(resource, action)] = authority
            return authority

        capture(connection, context, trigger.source_system_id, "source_event.read")
        launcher = cls(workflow, AssetService(runtime.engine, runtime.results.registry, capture))
        release, plan, source, output = launcher.load_release(
            connection, context, request, replay=replay,
        )
        if validate_release is not None:
            validate_release(release, plan)
        event = authenticated_trigger_event(connection, context, request, trigger)
        if replay:
            scope = RunScope(context.environment_id, context.organization_id, event.run_id)
            return runtime.stream.snapshot(connection, scope).run
        return workflow.schedule_published_workflow(
            connection, context, request, f"trigger:{event.event_id}", release["project_id"],
            plan, source, output, authorities=tuple(authorities.values()),
            origin=WorkflowModelIdentity(authentication=executor, scope=None), trigger=trigger,
        )

    def load_release(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        *, replay: bool,
    ) -> tuple[RowMapping, WorkflowDebugPlan, AssetContentView, AssetContentView]:
        release = self.lock_release(connection, context, request, replay=replay)
        evaluations = self.evaluations
        verify_release_dependencies(
            connection,
            evaluations.assets,
            context,
            release["definition"],
            release["dependencies"],
            model_gateway=self.executor.model_gateway,
        )
        plan, output = evaluations.read_workflow(
            connection,
            context,
            release["candidate_id"],
            release,
            allow_model_nodes=self.executor.model_gateway is not None,
        )
        source = evaluations.read_input_schema(connection, context, release)
        self.require_evaluated_workflow(release, plan, source, output)
        return release, plan, source, output

    def lock_release(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest,
        *, replay: bool,
    ) -> RowMapping:
        self.evaluations.require_current(
            connection, context, request.application_id, "application.read",
        )
        release = connection.execute(text("""
            SELECT CAST(:app AS uuid) AS application_id, active.*
            FROM catalog.lock_launch_release(:app,:manifest,:purpose,:replay) AS active
        """), {"app": request.application_id, "manifest": request.manifest_id,
               "purpose": context.purpose, "replay": replay}).mappings().one_or_none()
        if release is None or request.purpose != context.purpose:
            raise PermissionError("请求的版本不属于当前应用的有效发布")
        dependencies = release["dependencies"]
        if (
            request_digest(release["definition"]) != release["checksum"]
            or request_digest({"dependency_versions": dependencies}) != release["dependency_digest"]
            or release["definition"]["dependency_versions"] != dependencies
        ):
            raise PermissionError("运行配置摘要与当前发布清单不一致")
        self.evaluations.require_current(connection, context, release["project_id"], "project.read")
        return release

    @staticmethod
    def require_evaluated_workflow(
        release: RowMapping, plan: WorkflowDebugPlan, source: AssetContentView,
        output: AssetContentView,
    ) -> None:
        pinned = release["evaluated_dependencies"]["workflow_execution"]
        if (
            str(plan.revision_ref), plan.checksum, source.checksum, output.checksum,
        ) != (
            pinned["workflow_revision_ref"], pinned["workflow_sha256"],
            pinned["input_schema_sha256"], pinned["output_schema_sha256"],
        ):
            raise PermissionError("运行输入或工作流与原发布评估摘要不一致")


class PublishedWorkflowWorker:
    def __init__(self, executor: SchemaDebug, identity: IdentityService) -> None:
        self.executor = executor
        self.identity = identity

    def dispatch_once(self, environment_id: UUID, organization_id: UUID) -> bool:
        runtime = self.executor.runtime
        partition = RunScope(environment_id, organization_id, UUID(int=0))
        with runtime.engine.begin() as connection:
            set_scope(connection, partition)
            candidates = connection.execute(text("""
                SELECT r.run_id FROM runtime.run r
                WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                  AND (r.admission->'published_workflow'->'workflow') ? 'resume'
                  AND r.status IN ('Running','WaitingHuman')
                  AND (r.deadline_at<=statement_timestamp() OR EXISTS (
                    SELECT 1 FROM runtime.wait w
                    WHERE (w.environment_id,w.organization_id,w.run_id)
                        =(r.environment_id,r.organization_id,r.run_id)
                      AND w.status='Pending'
                      AND (w.document->>'expires_at')::timestamptz<=statement_timestamp()
                  ) OR (r.status='Running' AND EXISTS (
                    SELECT 1 FROM runtime.job j
                    WHERE (j.environment_id,j.organization_id,j.run_id)
                        =(r.environment_id,r.organization_id,r.run_id) AND j.queue=:queue
                      AND ((j.status='Ready' AND j.available_at<=statement_timestamp())
                        OR (j.status='Leased' AND j.lease_until<=statement_timestamp()))
                  )))
                ORDER BY r.created_at,r.run_id
            """), {**partition.parameters(), "queue": PUBLISHED_WORKFLOW_QUEUE}).scalars().all()
        for run_id in candidates:
            scope = RunScope(environment_id, organization_id, run_id)
            with runtime.engine.begin() as connection:
                set_scope(connection, scope)
                run = connection.execute(text("""
                    SELECT * FROM runtime.run WHERE environment_id=:environment_id
                      AND organization_id=:organization_id AND run_id=:run_id
                      AND status IN ('Running','WaitingHuman') FOR UPDATE SKIP LOCKED
                """), scope.parameters()).mappings().one_or_none()
                if run is not None and self._execute(connection, scope, dict(run)):
                    return True
        return False

    def _execute(self, connection: Connection, scope: RunScope, run: dict[str, Any]) -> bool:
        runtime = self.executor.runtime
        raw_wait = connection.execute(text("""
            SELECT document FROM runtime.wait WHERE environment_id=:environment_id
              AND organization_id=:organization_id AND run_id=:run_id
              AND document->>'wake_condition_ref'='workflow-debug-review'
        """), scope.parameters()).scalar_one_or_none()
        wait = WaitResult.model_validate(raw_wait) if raw_wait is not None else None
        now = datetime.now(UTC)
        if run["deadline_at"] <= now or (
            wait is not None and wait.status.value == "Pending" and wait.expires_at <= now
        ):
            runtime.expire_in_transaction(connection, scope, run["version"])
            return True
        if run["status"] != "Running":
            return False
        proof, _ = self.executor.fixed_workflow(run)
        origin = self.executor.read_model_identity(connection, scope)
        if origin is None:
            raise PermissionError("原发布工作流缺少发起授权")
        current = check_workflow_authority(
            self.identity, connection, scope, run["purpose"], proof.authorities,
            origin.authentication, origin.scope,
        )
        if isinstance(current, IdentityFailure):
            return False
        context = next((item for item in proof.authorities if item.action == "application.run"),
                       None)
        if context is None or (context.resource_id, context.executor_id, context.initiator_id) != (
            run["application_id"], run["executor_id"], run["initiator_id"],
        ):
            raise PermissionError("原发布工作流的授权与 Run 不一致")
        authorize = original_asset_authorizer(proof.authorities)
        launcher = PublishedWorkflowRuns(self.executor, AssetService(
            runtime.engine, runtime.results.registry, authorize,
        ))
        request = CreateRunRequest.model_validate({
            "application_id": run["application_id"], "manifest_id": run["manifest_id"],
            "purpose": run["purpose"], "deadline_at": run["deadline_at"],
            "session_id": None if run["input"].get("source_event_id") else run["session_id"],
            "input": run["input"],
        })
        event = None
        if request.input.source_event_id is not None:
            trigger = TriggerPublication.model_validate(run["admission"]["trigger"])
            if run["resumed_from_run_id"] is None:
                event = authenticated_trigger_event(connection, context, request, trigger)
                if event.run_id != scope.run_id:
                    raise PermissionError("原触发事件指向其他 Run")
            else:
                event = read_run_trigger_event(
                    connection, scope, request.input.source_event_id, request.application_id,
                    request.manifest_id, run["initiator_id"], request.purpose, trigger,
                )
        release = launcher.lock_release(connection, context, request, replay=True)
        if not launcher.evaluations.assets.published_dependencies_available(
            connection, context, release["dependencies"],
        ):
            return False
        plan, output = launcher.evaluations.read_workflow(
            connection,
            context,
            release["candidate_id"],
            release,
            allow_model_nodes=self.executor.model_gateway is not None,
        )
        source = launcher.evaluations.read_input_schema(connection, context, release)
        launcher.require_evaluated_workflow(release, plan, source, output)
        if wait is None:
            self.executor.execute_published_workflow(
                connection, scope, request, plan, source, output, release["checksum"],
                trigger_event=event,
            )
        else:
            self.executor.resume_review(
                connection, scope, run, wait, scope.run_id, None, trigger_event=event,
            )
        return True
