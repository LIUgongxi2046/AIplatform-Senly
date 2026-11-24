from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.governance_models import IntegrityState
from senly.contracts.runtime_models import Kind, RunWaitStatus, WaitResult
from senly.contracts.tool_models import ActionResult, ReceiptRef, Status1
from senly.fulfillment.models import SubmissionQueryInput, SubmissionState, SubmissionView
from senly.fulfillment.service import Fulfillment, FulfillmentFailure
from senly.identity.models import TrustedExecutionContext
from senly.integration.action_intents import ACTION_RESULT
from senly.runtime.admission import ActionPublication
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import (
    ExternalResolution,
    OriginalWriteReceipt,
    RunService,
    request_digest,
)

FULFILLMENT_RECEIPT_RULE = "urn:senly:fulfillment:completion:verified-receipt:1.0"
FULFILLMENT_SUBMISSION_QUEUE = "fulfillment-submit"
FULFILLMENT_RECONCILIATION_QUEUE = "fulfillment-reconcile"


def _lock_fulfillment_progress(connection: Connection, scope: RunScope) -> None:
    key = f"fulfillment:runtime:{scope.environment_id}:{scope.organization_id}:{scope.run_id}"
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": key},
    )


def fulfillment_submission_run(
    runs: RunService, context: TrustedExecutionContext, run_ref: str
) -> tuple[RunScope, UUID, datetime, ActionPublication | None]:
    scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
    with runs.engine.begin() as connection:
        set_scope(connection, scope)
        row = connection.execute(
            text(
                "SELECT r.run_id,r.initiator_id,r.executor_id,r.purpose,r.deadline_at,"
                "s.step_id,r.admission "
                "FROM runtime.run r JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id) "
                "JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id) "
                "WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id "
                "AND r.run_id::text=:run_ref AND s.node_key='submit-business-document' "
                "AND s.activation_no=0 AND j.queue=:queue"
            ),
            {**scope.parameters(), "run_ref": run_ref, "queue": FULFILLMENT_SUBMISSION_QUEUE},
        ).one_or_none()
    if row is None:
        raise FulfillmentFailure(409, "SUBMISSION_RUN_UNAVAILABLE", "当前任务没有正式建单步骤")
    if (row.initiator_id, row.executor_id, row.purpose) != (
        context.initiator_id,
        context.executor_id,
        context.purpose,
    ):
        raise FulfillmentFailure(403, "SUBMISSION_RUN_SCOPE_DENIED", "建单与原任务授权范围不一致")
    node = next(
        item for item in row.admission["nodes"] if item["node_key"] == "submit-business-document"
    )
    action = node.get("action")
    publication = (
        ActionPublication(UUID(action["definition_version"]), UUID(action["source_system_id"]))
        if action is not None
        else None
    )
    return (
        RunScope(scope.environment_id, scope.organization_id, row.run_id),
        row.step_id,
        row.deadline_at,
        publication,
    )


def persist_fulfillment_unknown(
    fulfillment: Fulfillment,
    runs: RunService,
    context: TrustedExecutionContext,
    scope: RunScope,
    step_id: UUID,
    deadline_at: datetime,
    submission: SubmissionView,
    *,
    worker_id: UUID,
    revalidate: Callable[[Connection], None],
) -> tuple[UUID, bool]:
    if (
        submission.state is not SubmissionState.UNKNOWN
        or submission.request_id is None
        or (submission.environment_id, submission.organization_id, submission.run_ref)
        != (str(scope.environment_id), str(scope.organization_id), str(scope.run_id))
    ):
        raise FulfillmentFailure(409, "SUBMISSION_RUN_CHANGED", "原建单请求与当前任务不一致")
    request_id = UUID(submission.request_id)
    wait_id = uuid5(step_id, f"fulfillment_request/{request_id}")
    reconciliation_job_id = uuid5(wait_id, "reconciliation")
    with runs.engine.begin() as connection:
        set_scope(connection, scope)
        revalidate(connection)
        _lock_fulfillment_progress(connection, scope)
        previous = connection.scalar(
            text(
                "SELECT document FROM runtime.wait WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND wait_id=:wait_id"
            ),
            {**scope.parameters(), "wait_id": wait_id},
        )
        if previous is not None:
            wait = WaitResult.model_validate(previous)
            if (wait.step_id, wait.object_id, wait.parameter_hash) != (
                step_id,
                request_id,
                submission.parameter_digest,
            ):
                raise FulfillmentFailure(409, "SUBMISSION_WAIT_CHANGED", "原等待绑定内容已经变化")
            return wait_id, False

        lease = runs.claim_step(scope, FULFILLMENT_SUBMISSION_QUEUE, worker_id, 30)
        if lease is None or lease.step_id != step_id:
            raise FulfillmentFailure(409, "SUBMISSION_STEP_UNAVAILABLE", "当前建单步骤无法登记等待")
        wait = WaitResult(
            schema_version="1.0.0",
            environment_id=scope.environment_id,
            organization_id=scope.organization_id,
            run_id=scope.run_id,
            step_id=step_id,
            wait_id=wait_id,
            version="1",
            kind=Kind.UNKNOWN_WRITE,
            status=RunWaitStatus.Pending,
            object_id=request_id,
            object_version=submission.version,
            parameter_hash=submission.parameter_digest,
            responsible_principal_id=context.initiator_id,
            responsible_role=None,
            expires_at=deadline_at,
            wake_condition_ref=FULFILLMENT_RECEIPT_RULE,
            question=None,
            answer_schema=None,
            source_ref=f"fulfillment_request/{request_id}",
            decision_ref=None,
            resolution_ref=None,
            evidence_refs=[],
        )
        unknown = ActionResult(
            action_id=request_id,
            version="1",
            status=Status1.Unknown,
            source_state=None,
            source_version=None,
            receipt_refs=[],
            reconciliation_job_id=reconciliation_job_id,
        )
        connection.execute(
            text(
                "INSERT INTO runtime.job(job_id,environment_id,organization_id,run_id,step_id,"
                "queue,available_at,status) VALUES(:job_id,:environment_id,:organization_id,"
                ":run_id,:step_id,:queue,statement_timestamp(),'Ready')"
            ),
            {
                **scope.parameters(),
                "job_id": reconciliation_job_id,
                "step_id": step_id,
                "queue": FULFILLMENT_RECONCILIATION_QUEUE,
            },
        )
        runs.results.save(
            connection,
            scope,
            result_ref=uuid5(wait_id, "action-result"),
            resource_type="action",
            object_id=request_id,
            version=1,
            schema_id=ACTION_RESULT,
            schema_version="1.0.0",
            content=unknown.model_dump(mode="json"),
        )
        runs.persist_waits_in_transaction(
            connection,
            lease,
            (wait,),
            lease.run_version,
            verify_unknown=lambda candidate: fulfillment.verify_unknown_wait(context, candidate),
        )
        return wait_id, True


def _verified_action(
    submission: SubmissionView, request_id: UUID, version: str
) -> tuple[ActionResult, str]:
    document = submission.document
    receipt = submission.latest_receipt
    if (
        document is None
        or receipt is None
        or receipt.integrity_state != IntegrityState.Complete.value
        or receipt.request_id != str(request_id)
        or receipt.request_number != submission.request_number
        or receipt.document_id != document.document_id
        or receipt.source_event_id != document.source_event_id
        or receipt.evidence_ref != document.source_event_id
        or receipt.result_at != document.issued_at
    ):
        raise FulfillmentFailure(409, "ORIGINAL_RECEIPT_INCOMPLETE", "原单据缺少对应的来源回执")
    return ActionResult(
        action_id=request_id,
        version=version,
        status=Status1.Verified,
        source_state=document.state.value,
        source_version=document.source_version,
        receipt_refs=[ReceiptRef(root=receipt.evidence_ref)],
        reconciliation_job_id=None,
    ), receipt.evidence_id


def persist_fulfillment_acceptance(
    runs: RunService,
    scope: RunScope,
    step_id: UUID,
    submission: SubmissionView,
    *,
    worker_id: UUID,
    revalidate: Callable[[Connection], None],
) -> UUID | None:
    if (
        submission.state is not SubmissionState.ACCEPTED
        or submission.request_id is None
        or (submission.environment_id, submission.organization_id, submission.run_ref)
        != (str(scope.environment_id), str(scope.organization_id), str(scope.run_id))
    ):
        raise FulfillmentFailure(409, "SUBMISSION_RUN_CHANGED", "原建单请求与当前任务不一致")
    request_id = UUID(submission.request_id)
    action, evidence_id = _verified_action(submission, request_id, "1")
    result_ref = uuid5(step_id, f"fulfillment-receipt/{evidence_id}")
    with runs.engine.begin() as connection:
        set_scope(connection, scope)
        revalidate(connection)
        _lock_fulfillment_progress(connection, scope)
        row = connection.execute(
            text(
                "SELECT s.result_ref,r.status AS run_status,EXISTS (SELECT 1 FROM runtime.wait w "
                "WHERE (w.environment_id,w.organization_id,w.run_id,w.step_id)="
                "(s.environment_id,s.organization_id,s.run_id,s.step_id) "
                "AND w.kind='UNKNOWN_WRITE' AND w.document->>'object_id'=:request_id) AS waits "
                "FROM runtime.step s JOIN runtime.run r "
                "USING(environment_id,organization_id,run_id) "
                "WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id "
                "AND s.run_id=:run_id AND s.step_id=:step_id"
            ),
            {**scope.parameters(), "step_id": step_id, "request_id": str(request_id)},
        ).one()
        run_stopped = row.run_status in {"Cancelled", "Expired", "Failed"}
        if row.result_ref == result_ref or row.waits or run_stopped:
            return None
        if row.result_ref is not None:
            raise FulfillmentFailure(409, "SUBMISSION_STEP_CHANGED", "建单步骤已绑定不同回执")
        lease = runs.claim_step(scope, FULFILLMENT_SUBMISSION_QUEUE, worker_id, 30)
        if lease is None or lease.step_id != step_id:
            raise FulfillmentFailure(409, "SUBMISSION_STEP_UNAVAILABLE", "当前建单步骤无法接收回执")
        runs.results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="action",
            object_id=request_id,
            version=1,
            schema_id=ACTION_RESULT,
            schema_version="1.0.0",
            content=action.model_dump(mode="json"),
        )
        runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
        return request_id


def verify_fulfillment_receipt_completion(connection: Connection, scope: RunScope) -> bool:
    verified_receipt = connection.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM runtime.step s JOIN runtime.result r "
            "USING (environment_id,organization_id,run_id,result_ref) "
            "WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id "
            "AND s.run_id=:run_id AND s.node_key='submit-business-document' "
            "AND s.status='Succeeded' AND r.resource_type='action' AND r.version=1 "
            "AND r.schema_id=:schema_id AND r.content->>'status'='Verified' "
            "AND r.content->>'action_id'=r.object_id::text "
            "AND jsonb_array_length(r.content->'receipt_refs')>0) "
            "OR EXISTS (SELECT 1 FROM runtime.wait w JOIN runtime.step s "
            "USING (environment_id,organization_id,run_id,step_id) JOIN runtime.result r "
            "USING (environment_id,organization_id,run_id) "
            "WHERE w.environment_id=:environment_id AND w.organization_id=:organization_id "
            "AND w.run_id=:run_id AND w.kind='UNKNOWN_WRITE' AND w.status='Resolved' "
            "AND s.node_key='submit-business-document' "
            "AND w.document->>'source_ref'='fulfillment_request/' || (w.document->>'object_id') "
            "AND starts_with(w.decision_document->>'resolution_ref', "
            "(w.document->>'source_ref') || '/receipts/') "
            "AND w.decision_document->>'outcome'='Succeeded' "
            "AND r.result_ref=(w.decision_document->>'result_ref')::uuid "
            "AND r.object_id=(w.document->>'object_id')::uuid AND r.resource_type='action' "
            "AND r.schema_id=:schema_id AND r.content->>'status'='Verified' "
            "AND jsonb_array_length(r.content->'receipt_refs')>0)"
        ),
        {**scope.parameters(), "schema_id": ACTION_RESULT},
    )
    return verified_receipt is True


def reconcile_fulfillment_write(
    fulfillment: Fulfillment,
    runs: RunService,
    context: TrustedExecutionContext,
    wait: WaitResult,
    reason: str,
    key: str,
    *,
    revalidate: Callable[[Connection], None],
) -> OriginalWriteReceipt | None:
    query_key = request_digest({"wait_id": str(wait.wait_id), "key": key})
    submission = fulfillment.query_submission(
        context,
        wait.object_id,
        SubmissionQueryInput(reason=reason),
        f"run-original-{query_key}",
        original_wait=wait,
    )
    if submission.state is not SubmissionState.ACCEPTED:
        return None
    action, evidence_id = _verified_action(submission, wait.object_id, "2")
    source_ref = f"fulfillment_request/{wait.object_id}"
    result_ref = uuid5(wait.wait_id, evidence_id)
    scope = RunScope(wait.environment_id, wait.organization_id, wait.run_id)

    def record_result(connection: Connection) -> None:
        revalidate(connection)
        runs.results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="action",
            object_id=wait.object_id,
            version=int(action.version),
            schema_id=ACTION_RESULT,
            schema_version="1.0.0",
            content=action.model_dump(mode="json"),
        )
        connection.execute(
            text(
                "UPDATE runtime.job SET status='Completed' WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id "
                "AND job_id=:job_id AND queue=:queue AND status='Ready'"
            ),
            {
                **scope.parameters(),
                "step_id": wait.step_id,
                "job_id": uuid5(wait.wait_id, "reconciliation"),
                "queue": FULFILLMENT_RECONCILIATION_QUEUE,
            },
        )

    resolution = ExternalResolution(
        event_id=UUID(evidence_id),
        source_ref=source_ref,
        resolution_ref=f"{source_ref}/receipts/{evidence_id}",
        object_version=wait.object_version,
        parameter_hash=wait.parameter_hash,
        outcome="Succeeded",
        postconditions_verified=True,
        result_ref=result_ref,
    )
    return OriginalWriteReceipt(resolution, record_result)
