from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import MetaData, Table, insert, select, text, update

from senly.cases.notifications import CaseNotifications
from senly.cases.reader import CaseReader
from senly.cases.schemas import utc, work_item_view
from senly.contracts.case_models import CompleteResourceInput, WorkItemView
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource


class WorkItemCompletions:
    def __init__(
        self, reader: CaseReader, audit: AuditStore, policies: RetentionPolicySource
    ) -> None:
        self.reader = reader
        self.audit = audit
        self.policies = policies
        self.notifications = CaseNotifications(reader.engine)
        metadata = MetaData(schema="cases")
        self.command = Table("command", metadata, autoload_with=reader.engine)
        self.revision = Table("resource_revision", metadata, autoload_with=reader.engine)

    def complete(
        self,
        item_id: UUID,
        request: CompleteResourceInput,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> WorkItemView:
        if expected_version is None:
            raise IdentityFailure(428, "WORK_ITEM_VERSION_REQUIRED", "处理需要当前If-Match版本")
        if not key.strip():
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        document = request.model_dump(mode="json")
        digest = parameter_digest(
            {"resource_id": str(item_id), "expected_version": expected_version, "input": document}
        )
        item = self.reader.tables["work-items"]
        case_table = self.reader.tables["cases"]
        with self.reader.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                },
            )
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                item_id,
                "work_item.complete",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            condition = (
                (item.c.environment_id == context.environment_id)
                & (item.c.organization_id == context.organization_id)
                & (item.c.work_item_id == item_id)
            )
            current = (
                connection.execute(select(item).where(condition).with_for_update())
                .mappings()
                .one_or_none()
            )
            if current is None:
                raise IdentityFailure(404, "CASE_RESOURCE_UNAVAILABLE", "当前范围没有对应岗位任务")
            prior = (
                connection.execute(
                    select(self.command).where(
                        self.command.c.environment_id == context.environment_id,
                        self.command.c.organization_id == context.organization_id,
                        self.command.c.executor_id == context.executor_id,
                        self.command.c.operation == "completeWorkItem",
                        self.command.c.idempotency_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "原请求对应不同处理内容")
                return work_item_view(prior["response"])
            if str(current["version"]) != expected_version:
                raise IdentityFailure(409, "WORK_ITEM_VERSION_CONFLICT", "岗位任务版本已经变化")
            if current["owner_id"] != context.executor_id:
                raise IdentityFailure(
                    403, "WORK_ITEM_RECEIVER_REQUIRED", "岗位任务需要当前责任人处理"
                )
            if current["status"] != "InProgress":
                raise IdentityFailure(409, "WORK_ITEM_STATE_CONFLICT", "岗位任务尚未接收或已经结束")
            now = datetime.now(UTC)
            policy = self.policies.current(context)
            if (
                policy.environment_id != context.environment_id
                or policy.organization_id != context.organization_id
                or not policy.source_ref.strip()
                or not policy.valid_from <= now < policy.valid_until
            ):
                raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
            receipt_id = uuid4()
            version = int(current["version"]) + 1
            values = {
                **{
                    name: utc(current[name])
                    if isinstance(current[name], datetime)
                    else current[name]
                    for name in WorkItemView.model_fields
                },
                "version": str(version),
                "updated_at": now,
                "status": "Completed",
                "result_ref": request.result_refs[0].root,
            }
            view = WorkItemView.model_validate(values)
            payload = view.model_dump(mode="json")
            connection.execute(
                update(item)
                .where(condition)
                .values(
                    version=version,
                    updated_at=now,
                    status="Completed",
                    result_ref=request.result_refs[0].root,
                    receipt_ref=receipt_id,
                )
            )
            connection.execute(
                insert(self.revision).values(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    case_id=current["case_id"],
                    resource_kind="work_item",
                    resource_id=item_id,
                    version=version,
                    payload={
                        **payload,
                        "completion": document,
                        "receipt_ref": str(receipt_id),
                    },
                    actor_id=context.executor_id,
                    recorded_at=now,
                )
            )
            connection.execute(
                insert(self.command).values(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    command_id=uuid4(),
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                    case_id=current["case_id"],
                    executor_id=context.executor_id,
                    operation="completeWorkItem",
                    idempotency_key=key,
                    parameter_hash=digest,
                    resource_id=item_id,
                    result_version=version,
                    response=payload,
                )
            )
            case = (
                connection.execute(
                    select(case_table).where(
                        case_table.c.environment_id == context.environment_id,
                        case_table.c.organization_id == context.organization_id,
                        case_table.c.case_id == current["case_id"],
                    )
                )
                .mappings()
                .one()
            )
            evidence = dict.fromkeys(
                [policy.source_ref, *(reference.root for reference in request.result_refs)]
            )
            self.audit.append(
                connection,
                context,
                AuditEventDraft(
                    event_id=receipt_id,
                    resource_id=item_id,
                    event_type="completeWorkItem",
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=now,
                    object_ref="urn:senly:cases:work-item:" + str(item_id),
                    object_version=str(version),
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=root) for root in evidence],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            self.notifications.enqueue_case(
                connection,
                context,
                current["case_id"],
                int(case["version"]),
                {current["owner_id"], current["created_by"], case["owner_id"]},
                receipt_id,
                "completeWorkItem",
                now,
                source_ref="urn:senly:cases:work-item:"
                + str(item_id)
                + ":version:"
                + str(version),
                source_event_key="completeWorkItem:" + str(item_id) + ":" + str(version),
            )
            return view
