from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import WaitDecisionResult
from senly.contracts.runtime_models import QuestionType
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.human_approval import (
    APPROVAL_QUEUE,
    APPROVAL_RECEIPT,
    HumanApprovalPublication,
    approval_wait,
)
from senly.runtime.results import RunScope, set_scope

from .questions import AgentQuestions, QuestionBinding

type WorkerAuthorization = Callable[[Connection, UUID, str], TrustedExecutionContext]


class HumanApprovalWorker:
    def __init__(self, questions: AgentQuestions) -> None:
        self.questions = questions
        self.runs = questions.runs

    def run_once(self, scope: RunScope, owner: UUID, authorize: WorkerAuthorization) -> bool:
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            candidate = connection.execute(text(
                "SELECT r.application_id,r.initiator_id,r.purpose FROM runtime.run r "
                "WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id "
                "AND r.run_id=:run_id AND r.status='Running' "
                "AND r.deadline_at>statement_timestamp() AND EXISTS ("
                "SELECT 1 FROM runtime.job j WHERE j.environment_id=r.environment_id "
                "AND j.organization_id=r.organization_id AND j.run_id=r.run_id AND j.queue=:queue "
                "AND (j.status='Ready' AND j.available_at<=statement_timestamp() "
                "OR j.status='Leased' AND j.lease_until<=statement_timestamp()))"
            ), {**scope.parameters(), "queue": APPROVAL_QUEUE}).one_or_none()
            if candidate is None:
                return False
            application = authorize(connection, candidate.application_id, "application.run")
            question = authorize(connection, scope.run_id, "wait.create")
            for context, resource_id, action in (
                (application, candidate.application_id, "application.run"),
                (question, scope.run_id, "wait.create"),
            ):
                if (
                    context.environment_id, context.organization_id, context.initiator_id,
                    context.executor_id, context.purpose, context.resource_id, context.action,
                ) != (
                    scope.environment_id, scope.organization_id, candidate.initiator_id,
                    application.executor_id, candidate.purpose, resource_id, action,
                ):
                    raise PermissionError("当前执行授权与原应用或原任务范围不一致")
                # 与决定写入保持一致，先取得身份锁，再取得 Run 锁。
                self.questions.authorize(connection, context, resource_id, action)
            lease = self.runs.claim_step(scope, APPROVAL_QUEUE, owner, 30, connection=connection)
            if lease is None:
                return False
            run = self.runs.stream.locked_run(connection, scope)
            node_key = connection.execute(text(
                "SELECT node_key FROM runtime.step WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND step_id=:step_id"
            ), {**scope.parameters(), "step_id": lease.step_id}).scalar_one()
            node = next(item for item in run["admission"]["nodes"] if item["node_key"] == node_key)
            publication = HumanApprovalPublication.model_validate(node["human_approval"])
            digest = parameter_digest({
                "run_id": str(scope.run_id), "step_id": str(lease.step_id),
                "manifest_id": str(run["manifest_id"]), "request_hash": run["request_hash"],
                "responsible_principal_id": str(run["initiator_id"]),
                "publication": publication.model_dump(mode="json"),
            })
            wait = approval_wait(connection, scope, lease.step_id)
            if wait is None:
                binding = QuestionBinding(
                    object_id=scope.run_id, object_version=str(lease.run_version),
                    parameter_hash=digest, question_type=QuestionType.CONFIRM_ACTION,
                    responsible_principal_id=run["initiator_id"], responsible_role=None,
                    wake_condition_ref=APPROVAL_QUEUE, answer_schema=None,
                )
                now = datetime.now(UTC)
                remaining = (run["deadline_at"] - now).total_seconds()
                expires_at = now + timedelta(seconds=min(publication.timeout_seconds, remaining))
                self.questions.ask(question, lease, binding, {
                    "question_type": binding.question_type.value,
                    "prompt_text": publication.prompt_text,
                    "object_ref": str(binding.object_id), "parameter_hash": digest,
                    "expires_at": expires_at.isoformat(),
                }, connection=connection)
                return True

            if (
                wait.wake_condition_ref != APPROVAL_QUEUE or wait.parameter_hash != digest
                or wait.responsible_principal_id != run["initiator_id"] or wait.question is None
                or wait.question.question_type is not QuestionType.CONFIRM_ACTION
                or wait.question.prompt_text != publication.prompt_text
            ):
                raise PermissionError("原等待与发布的人工确认步骤不一致")
            decision = self.questions.read_decision(connection, question, lease, wait.wait_id)
            receipt = WaitDecisionResult(decision_id=decision.decision_ref, version=wait.version)
            result_ref = uuid5(lease.step_id, f"approval-receipt/{receipt.decision_id}")
            self.runs.results.save(
                connection, scope, result_ref=result_ref, resource_type="step_output",
                object_id=lease.step_id, version=int(receipt.version),
                schema_id=APPROVAL_RECEIPT, schema_version="1.0.0",
                content=receipt.model_dump(mode="json"),
            )
            self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
            return True
