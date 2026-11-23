import asyncio
from collections.abc import AsyncGenerator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from cronsim import CronSim
from fastapi import FastAPI
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Row
from starlette.concurrency import run_in_threadpool
from starlette.types import Lifespan

from senly.catalog.launch import PublishedWorkflowRuns
from senly.contracts.core_models import Kind
from senly.contracts.models import CreateRunRequest
from senly.contracts.personal_models import ScheduleOccurrenceDisposition, ScheduleOverlapPolicy
from senly.contracts.workflow_models import WorkflowLabel
from senly.contracts.workflow_trigger_models import ScheduleTriggerDraft
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.budget import Amount

from .admission import Admission
from .lifecycle import TERMINAL_STATES
from .results import RunScope, set_scope
from .schema_debug import SchemaDebug
from .service import RunService, request_digest
from .trigger_events import (
    CronInputTemplate,
    CronTriggerEvent,
    TriggerPublication,
    TriggerRunEvent,
    lock_trigger_state,
    trigger_enabled,
)


class CronConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cron: Annotated[str, Field(min_length=1, max_length=128)]
    timezone: Annotated[str, Field(min_length=1, max_length=64)]
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    start_window_seconds: Annotated[int, Field(gt=0)]
    run_timeout_seconds: Annotated[int, Field(gt=0)]
    maximum_concurrency: Annotated[int, Field(gt=0)]
    overlap_policy: ScheduleOverlapPolicy
    budget_scope_id: UUID
    budget_currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    minimum_budget: Amount
    input_template: CronInputTemplate
    event_payload: dict[str, JsonValue]
    delegation_id: UUID | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> "CronConfiguration":
        if self.ends_at <= self.starts_at or len(self.cron.split()) != 5:
            raise ValueError("定时触发需要五段 Cron 和有效的计划区间")
        CronSim(self.cron, self.starts_at.astimezone(ZoneInfo(self.timezone)))
        return self

    def next_after(self, after: datetime) -> datetime | None:
        local = after.astimezone(ZoneInfo(self.timezone))
        following = next(CronSim(self.cron, local), None)
        if following is None or following.astimezone(UTC) >= self.ends_at:
            return None
        return following.astimezone(UTC)


@dataclass(frozen=True)
class CatalogCronPublication:
    application_id: UUID
    manifest_id: UUID
    name: str
    trigger: TriggerPublication


class StoredCatalogCronBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    version: Literal[1] = 1
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    name: WorkflowLabel
    trigger: TriggerPublication
    configuration: CronConfiguration


@dataclass(frozen=True)
class PublishedCron:
    environment_id: UUID
    organization_id: UUID
    purpose: str
    admission: Admission | CatalogCronPublication
    configuration: CronConfiguration

    def trigger(self, trigger_id: UUID) -> TriggerPublication:
        trigger = self.admission.trigger
        node_key = "trigger-schedule"
        if isinstance(self.admission, CatalogCronPublication):
            expected = catalog_schedule_id(self.admission.application_id, self.admission.name)
            if trigger_id != expected:
                raise PermissionError("定时触发编号与发布声明不一致")
            node_key = f"trigger-schedule:{expected}"
        if trigger is None or (trigger.trigger_id, trigger.node_key) != (trigger_id, node_key):
            raise PermissionError("当前定时触发器未绑定已发布入口")
        return trigger


def catalog_schedule_id(application_id: UUID, trigger_name: str) -> UUID:
    return uuid5(application_id, f"workflow/schedule/{trigger_name.casefold()}")


@dataclass(frozen=True)
class CronOccurrence:
    occurrence_id: UUID
    scheduled_at: datetime
    window_ends_at: datetime
    disposition: ScheduleOccurrenceDisposition
    decision_code: str
    run_id: UUID | None


class CronScheduler:
    def __init__(
        self, runs: RunService, identity: IdentityService,
        publication_for: Callable[[UUID], PublishedCron], *, workflow: SchemaDebug | None = None,
    ) -> None:
        if not isinstance(identity.store, PostgresIdentityStore):
            raise ValueError("定时触发需要持久身份及当前事务授权")
        if runs.mode != identity.settings.mode:
            raise ValueError("定时触发与身份服务环境模式不一致")
        self.runs = runs
        self.identity = identity
        self.store = identity.store
        self.publication_for = publication_for
        if workflow is not None and workflow.runtime is not runs:
            raise ValueError("定时触发工作流需要使用原运行服务")
        self.workflow = workflow if workflow is not None else SchemaDebug(runs)

    def _publication(self, trigger_id: UUID) -> tuple[PublishedCron, TriggerPublication]:
        release = self.publication_for(trigger_id)
        if release.environment_id != self.identity.settings.environment_id:
            raise PermissionError("定时触发发布超出当前身份环境")
        return release, release.trigger(trigger_id)

    @staticmethod
    def _parameters(release: PublishedCron, trigger: TriggerPublication) -> dict[str, Any]:
        admission = release.admission
        if isinstance(admission, CatalogCronPublication):
            publication = {"catalog": {
                "application_id": str(admission.application_id),
                "manifest_id": str(admission.manifest_id),
                "name": admission.name,
                "trigger": trigger.model_dump(mode="json"),
            }}
        else:
            publication = {
                "admission": admission.document(),
                "business_state": admission.business_state.model_dump(mode="json"),
            }
        return {
            "environment_id": release.environment_id,
            "organization_id": release.organization_id,
            "trigger_id": trigger.trigger_id,
            "revision": trigger.revision,
            "application_id": release.admission.application_id,
            "manifest_id": release.admission.manifest_id,
            "node_key": trigger.node_key,
            "digest": request_digest({
                "purpose": release.purpose,
                **publication,
                "configuration": release.configuration.model_dump(mode="json"),
            }),
        }

    @staticmethod
    def _lock(connection: Connection, release: PublishedCron, trigger: TriggerPublication) -> None:
        set_scope(connection, RunScope(
            release.environment_id, release.organization_id, trigger.trigger_id,
        ))
        lock_trigger_state(
            connection, release.environment_id, release.organization_id,
            release.admission.application_id, trigger.node_key,
        )

    @staticmethod
    def _publication_enabled(
        connection: Connection, release: PublishedCron, trigger: TriggerPublication,
        values: dict[str, Any],
    ) -> bool:
        if not isinstance(release.admission, CatalogCronPublication):
            managed = connection.scalar(text("""
                SELECT EXISTS(SELECT 1 FROM catalog.release_manifest
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND manifest_id=:manifest_id)
            """), values)
            if managed:
                raise PermissionError("目录发布的定时任务需要绑定已发布声明")
            return True
        original = connection.execute(text("""
            SELECT definition,checksum,revision
            FROM catalog.lock_launch_release(:application_id,:manifest_id,:purpose,false)
        """), {**values, "purpose": release.purpose}).mappings().one_or_none()
        if original is None:
            return False
        definition = original["definition"]
        if request_digest(definition) != original["checksum"] or (
            str(original["revision"]), definition["budget_scope_id"],
        ) != (trigger.revision, str(release.configuration.budget_scope_id)):
            raise PermissionError("定时触发版本或预算与原发布清单不一致")
        record = next((
            item for item in definition.get("workflow_triggers", [])
            if item["name"] == release.admission.name and item["kind"] == "SCHEDULE"
        ), None)
        if record is None:
            raise PermissionError("生效清单缺少原定时触发声明")
        schedule = ScheduleTriggerDraft.model_validate(record)
        if (schedule.cron, schedule.timezone) != (
            release.configuration.cron, release.configuration.timezone,
        ):
            raise PermissionError("定时规则与生效清单不一致")
        return schedule.enabled

    def register(self, trigger_id: UUID) -> bool:
        release, trigger = self._publication(trigger_id)
        config = release.configuration
        values = self._parameters(release, trigger)
        self.runs.results.registry.validate_reference(
            trigger.event_schema_ref, config.event_payload,
        )
        if isinstance(release.admission, Admission):
            self.runs.results.registry.validate_reference(
                release.admission.input_schema_ref, config.input_template.variables,
            )
        # 调度精度为分钟，开始时点本身恰好命中 Cron 时保留该次执行。
        start = config.starts_at.astimezone(UTC)
        first_after = start if start.second or start.microsecond else start - timedelta(minutes=1)
        with self.runs.engine.begin() as connection:
            self._lock(connection, release, trigger)
            if self.publication_for(trigger_id) != release:
                raise PermissionError("定时触发发布已经变化")
            if not self._publication_enabled(connection, release, trigger, values):
                return False
            connection.execute(text("""
                INSERT INTO runtime.cron_schedule(environment_id,organization_id,trigger_id,
                    trigger_revision,application_id,manifest_id,node_key,publication_digest,
                    cron,timezone,next_run_at)
                VALUES(:environment_id,:organization_id,:trigger_id,:revision,:application_id,
                    :manifest_id,:node_key,:digest,:cron,:timezone,:next_run_at)
                ON CONFLICT DO NOTHING
            """), {
                **values, "cron": config.cron, "timezone": config.timezone,
                "next_run_at": config.next_after(first_after),
            })
            self._schedule_row(connection, values)
            if isinstance(release.admission, CatalogCronPublication):
                binding = StoredCatalogCronBinding(
                    purpose=release.purpose, name=release.admission.name,
                    trigger=trigger, configuration=config,
                ).model_dump(mode="json")
                connection.execute(text("""
                    INSERT INTO runtime.catalog_cron_binding(environment_id,organization_id,
                        trigger_id,trigger_revision,document)
                    VALUES(:environment_id,:organization_id,:trigger_id,:revision,:document)
                    ON CONFLICT DO NOTHING
                """).bindparams(bindparam("document", type_=JSONB)), {
                    **values, "document": binding,
                })
                persisted = connection.execute(text("""
                    SELECT document FROM runtime.catalog_cron_binding
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND trigger_id=:trigger_id AND trigger_revision=:revision
                """), values).scalar_one()
                if persisted != binding:
                    raise PermissionError("定时服务配置与原登记不一致")
            return True

    @staticmethod
    def _schedule_row(connection: Connection, values: dict[str, Any]) -> Row[Any]:
        row = connection.execute(text("""
            SELECT publication_digest,next_run_at FROM runtime.cron_schedule
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND trigger_id=:trigger_id AND trigger_revision=:revision
        """), values).one_or_none()
        if row is None or row.publication_digest != values["digest"]:
            raise PermissionError("定时触发配置与已登记发布版本不一致")
        return row

    def tick(self, trigger_id: UUID, executor: AuthenticatedIdentity) -> CronOccurrence | None:
        release, trigger = self._publication(trigger_id)
        return self._tick(release, trigger, executor, verify_provider=True)

    def sweep_catalog(
        self, organization_id: UUID, executor_for: Callable[[UUID], AuthenticatedIdentity | None],
    ) -> None:
        environment_id = self.identity.settings.environment_id
        scope = RunScope(environment_id, organization_id, UUID(int=0))
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            due = connection.execute(text("""
                SELECT s.application_id,s.manifest_id,s.trigger_id,s.trigger_revision,
                       s.publication_digest,b.document
                FROM runtime.cron_schedule s JOIN runtime.catalog_cron_binding b
                    USING(environment_id,organization_id,trigger_id,trigger_revision)
                JOIN LATERAL (
                    SELECT p.manifest_id,p.status FROM catalog.release_pointer p
                    WHERE (p.environment_id,p.organization_id,p.application_id)
                        =(s.environment_id,s.organization_id,s.application_id)
                      AND p.effective_at<=statement_timestamp()
                    ORDER BY p.version DESC LIMIT 1
                ) active ON active.manifest_id=s.manifest_id AND active.status='ACTIVE'
                WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id
                  AND s.next_run_at<=statement_timestamp()
                ORDER BY s.next_run_at,s.trigger_id,s.trigger_revision
            """), scope.parameters()).all()
        for row in due:
            binding = StoredCatalogCronBinding.model_validate(row.document)
            release = PublishedCron(
                environment_id, organization_id, binding.purpose,
                CatalogCronPublication(
                    row.application_id, row.manifest_id, binding.name, binding.trigger,
                ), binding.configuration,
            )
            trigger = release.trigger(row.trigger_id)
            if (trigger.revision, self._parameters(release, trigger)["digest"]) != (
                row.trigger_revision, row.publication_digest,
            ):
                raise PermissionError("定时恢复配置与原发布登记不一致")
            self._tick(release, trigger, executor_for(trigger.executor_id), verify_provider=False)

    def _tick(
        self, release: PublishedCron, trigger: TriggerPublication,
        executor: AuthenticatedIdentity | None, *, verify_provider: bool,
    ) -> CronOccurrence | None:
        values = self._parameters(release, trigger)
        config = release.configuration
        if executor is not None:
            identity_record = self.identity.read_current(executor)
            if (identity_record.principal.kind, identity_record.principal.principal_id) != (
                Kind.SERVICE, trigger.executor_id,
            ):
                raise PermissionError("定时触发需要发布绑定的可信服务身份")
        with self.runs.engine.begin() as connection:
            self._lock(connection, release, trigger)
            if verify_provider and self.publication_for(trigger.trigger_id) != release:
                raise PermissionError("定时触发发布已经变化")
            if not self._publication_enabled(connection, release, trigger, values):
                return None
            scheduled_at = self._schedule_row(connection, values).next_run_at
            now: datetime = connection.scalar(text("SELECT statement_timestamp()"))
            if scheduled_at is None or scheduled_at > now:
                return None
            window_ends_at = min(
                scheduled_at + timedelta(seconds=config.start_window_seconds), config.ends_at,
            )
            scheduled_utc = scheduled_at.astimezone(UTC).isoformat()
            occurrence_id = uuid5(trigger.trigger_id, f"{trigger.revision}:{scheduled_utc}")
            status, reason, run_id = self._admit_occurrence(
                connection, release, trigger, executor, occurrence_id, scheduled_at,
                window_ends_at, values,
            )
            if status is None:
                return None
            connection.execute(text("""
                INSERT INTO runtime.cron_occurrence(environment_id,organization_id,occurrence_id,
                    trigger_id,trigger_revision,scheduled_at,window_ends_at,disposition,
                    decision_code,decided_at,run_id)
                VALUES(:environment_id,:organization_id,:occurrence_id,:trigger_id,:revision,
                    :scheduled_at,:window_ends_at,:status,:reason,statement_timestamp(),:run_id)
            """), {
                **values, "occurrence_id": occurrence_id, "scheduled_at": scheduled_at,
                "window_ends_at": window_ends_at, "status": status.value, "reason": reason,
                "run_id": run_id,
            })
            connection.execute(text("""
                UPDATE runtime.cron_schedule SET next_run_at=:next_run_at
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND trigger_id=:trigger_id AND trigger_revision=:revision
            """), {**values, "next_run_at": config.next_after(scheduled_at)})
            return CronOccurrence(
                occurrence_id, scheduled_at, window_ends_at, status, reason, run_id,
            )

    def _admit_occurrence(
        self, connection: Connection, release: PublishedCron, trigger: TriggerPublication,
        executor: AuthenticatedIdentity | None, occurrence_id: UUID, scheduled_at: datetime,
        window_ends_at: datetime, values: dict[str, Any],
    ) -> tuple[ScheduleOccurrenceDisposition | None, str, UUID | None]:
        disposition = ScheduleOccurrenceDisposition
        if connection.scalar(text("SELECT statement_timestamp()")) >= window_ends_at:
            return disposition.MISSED, "START_WINDOW_EXPIRED", None
        state_scope = (
            connection, release.environment_id, release.organization_id,
            release.admission.application_id, trigger.node_key,
        )
        if not trigger_enabled(*state_scope) or not trigger_enabled(*state_scope, at=scheduled_at):
            return disposition.CANCELLED, "TRIGGER_PAUSED", None
        if executor is None:
            return disposition.REJECTED, "AUTHORIZATION_DENIED", None
        config = release.configuration
        context = self.identity.check_authorization(
            self.identity.read_current(executor), AccessRequest(
                environment_id=release.environment_id, organization_id=release.organization_id,
                resource_id=release.admission.application_id, action="application.run",
                purpose=release.purpose, delegation_id=config.delegation_id,
            ), self.store.read_identity,
        )
        if isinstance(context, IdentityFailure) or (
            context.budget_scope_id != config.budget_scope_id
        ):
            return disposition.REJECTED, "AUTHORIZATION_DENIED", None
        require_current_authorization(
            connection, self.store, self.identity, context, context.resource_id, context.action,
            restricted_locks=True, authenticated_identity=executor,
        )
        active = connection.scalar(text("""
            SELECT count(*) FROM runtime.cron_occurrence c JOIN runtime.run r
              USING(environment_id,organization_id,run_id)
            WHERE c.environment_id=:environment_id AND c.organization_id=:organization_id
              AND c.trigger_id=:trigger_id AND r.status<>ALL(:terminal_states)
        """), {**values, "terminal_states": list(TERMINAL_STATES)})
        if active >= config.maximum_concurrency:
            if config.overlap_policy is ScheduleOverlapPolicy.WAIT:
                return None, "WAITING_FOR_PREVIOUS_RUN", None
            return disposition.SKIPPED_OVERLAP, "CONCURRENCY_LIMIT", None
        budget_allows = connection.scalar(text("""
            SELECT metering.cron_budget_allows(:environment_id,:organization_id,:budget_id,
                                             :currency,:minimum)
        """), {
            **values, "budget_id": config.budget_scope_id, "currency": config.budget_currency,
            "minimum": config.minimum_budget,
        })
        if not budget_allows:
            return disposition.REJECTED, "BUDGET_DENIED", None
        now: datetime = connection.scalar(text("SELECT statement_timestamp()"))
        if now >= window_ends_at:
            return disposition.MISSED, "START_WINDOW_EXPIRED", None
        run_id = self._start(
            connection, release, trigger, context, occurrence_id, scheduled_at, window_ends_at, now,
            executor,
        )
        return disposition.CREATED, "RUN_CREATED", run_id

    def _start(
        self, connection: Connection, release: PublishedCron, trigger: TriggerPublication,
        context: TrustedExecutionContext, occurrence_id: UUID, scheduled_at: datetime,
        window_ends_at: datetime, now: datetime, executor: AuthenticatedIdentity,
    ) -> UUID:
        config = release.configuration
        run_id = uuid4()
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        event = CronTriggerEvent(
            trigger_id=trigger.trigger_id, trigger_revision=trigger.revision,
            source_system_id=trigger.source_system_id, external_event_id=str(occurrence_id),
            scheduled_at=scheduled_at, window_ends_at=window_ends_at,
            source_object_id=str(trigger.trigger_id), source_object_version=trigger.revision,
            input_template=config.input_template, payload=config.event_payload,
        )
        receipt = TriggerRunEvent(
            event_id=occurrence_id, run_id=run_id, application_id=context.resource_id,
            manifest_id=release.admission.manifest_id, initiator_id=context.initiator_id,
            purpose=context.purpose, publication=trigger, event=event, received_at=now,
        )
        connection.execute(text("""
            INSERT INTO runtime.trigger_event(environment_id,organization_id,event_id,run_id,
                trigger_id,trigger_revision,source_system_id,external_event_id,nonce,
                body_digest,document)
            VALUES(:environment_id,:organization_id,:event_id,:run_id,:trigger_id,:revision,
                :source,:external_event_id,:nonce,:digest,:document)
        """).bindparams(bindparam("document", type_=JSONB)), {
            **scope.parameters(), "event_id": occurrence_id, "trigger_id": trigger.trigger_id,
            "revision": trigger.revision, "source": trigger.source_system_id,
            "external_event_id": event.external_event_id, "nonce": f"cron:{occurrence_id}",
            "digest": request_digest(event.model_dump(mode="json")),
            "document": receipt.model_dump(mode="json"),
        })
        request = CreateRunRequest.model_validate({
            "application_id": receipt.application_id, "manifest_id": receipt.manifest_id,
            "deadline_at": now + timedelta(seconds=config.run_timeout_seconds),
            "purpose": receipt.purpose,
            "input": {**config.input_template.model_dump(), "source_event_id": occurrence_id},
        })
        if isinstance(release.admission, CatalogCronPublication):
            PublishedWorkflowRuns.submit_triggered(
                self.workflow, self.identity, connection, context, executor, trigger, request,
            )
            return run_id
        created = self.runs.create(
            context, request, f"trigger:{occurrence_id}", connection=connection,
            trigger_admission=release.admission,
        )
        self.runs.activate(scope, int(created.version), authorized=True, connection=connection)
        return run_id

@dataclass(frozen=True)
class CatalogCronDispatch:
    organization_id: UUID
    executor_for: Callable[[UUID], AuthenticatedIdentity | None]


@dataclass(frozen=True)
class CronWorker:
    scheduler: CronScheduler
    bindings: Callable[[], Iterable[tuple[UUID, AuthenticatedIdentity]]]
    poll_interval_seconds: float
    catalog: CatalogCronDispatch | None = None

    def sweep(self) -> None:
        for trigger_id, identity in self.bindings():
            if self.scheduler.register(trigger_id):
                self.scheduler.tick(trigger_id, identity)
        if self.catalog is not None:
            self.scheduler.sweep_catalog(self.catalog.organization_id, self.catalog.executor_for)

    async def run(self, stop: asyncio.Event) -> None:
        async with asyncio.TaskGroup() as tasks:
            stopping = tasks.create_task(stop.wait())
            while not stopping.done():
                await asyncio.wait((stopping,), timeout=self.poll_interval_seconds)
                if not stop.is_set():
                    await run_in_threadpool(self.sweep)


def install_cron_worker(application: FastAPI, runs: RunService, worker: CronWorker) -> None:
    if worker.scheduler.runs is not runs or (
        worker.scheduler.identity is not application.state.identity_service
    ):
        raise ValueError("定时调度需要使用应用当前的运行和身份服务")
    if worker.poll_interval_seconds <= 0:
        raise ValueError("定时调度轮询间隔无效")
    original = application.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[Mapping[str, Any] | None]:
        async with original(app) as state, asyncio.TaskGroup() as tasks:
            stop = asyncio.Event()
            await run_in_threadpool(worker.sweep)
            tasks.create_task(worker.run(stop))
            try:
                yield state
            finally:
                stop.set()

    application.router.lifespan_context = cast(Lifespan[FastAPI], lifespan)
