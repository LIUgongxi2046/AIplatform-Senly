from datetime import UTC, date, datetime
from hashlib import sha256
from uuid import UUID, uuid5

from sqlalchemy import text, update
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_upgrade_models import (
    FinalStatus,
    OnlineEvalRule,
    TrajectorySnapshot,
)
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import RunScope, set_scope

from .errors import reject
from .privacy import sanitize
from .store import candidates, locked, online_rules, scope_filter, scoped_transaction, view

ONLINE_EVAL_TOPIC = "harness.eval.requested"


def configure_online_rule(
    engine: Engine, context: TrustedExecutionContext, application_id: UUID, dataset_version: UUID,
    sample_rate: int, budget: int, minimum: float, key: str,
) -> OnlineEvalRule:
    rule_id = uuid5(application_id, f"{context.executor_id}/harness-evaluation/{key}")
    with scoped_transaction(engine, context) as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                           {"key": str(rule_id)})
        values = {
            "environment": context.environment_id, "organization": context.organization_id,
            "application": application_id, "dataset": dataset_version, "rule": rule_id,
            "sample_rate": sample_rate, "budget": budget, "minimum": minimum,
        }
        dataset = connection.execute(text("""
            SELECT revision.asset_id
            FROM assets.revision revision JOIN catalog.application app
                USING(environment_id,organization_id,project_id)
            WHERE app.environment_id=:environment AND app.organization_id=:organization
                AND app.application_id=:application AND revision.asset_revision_id=:dataset
                AND revision.kind='EVALUATION_DATASET' AND revision.status='Published'
        """), values).scalar_one_or_none()
        if dataset is None:
            reject(422, "HARNESS_DATASET_UNAVAILABLE", "需要同一项目的已发布评估集修订")
        row = connection.execute(text("""
            INSERT INTO harness.online_eval_rule (
                environment_id,organization_id,application_id,target_dataset_id,rule_id,
                sample_rate_pct,daily_token_budget,minimum_score,budget_day
            ) VALUES (:environment,:organization,:application,:target,:rule,:sample_rate,
                      :budget,:minimum,(now() AT TIME ZONE 'UTC')::date)
            ON CONFLICT (environment_id,organization_id,rule_id) DO NOTHING
            RETURNING *
        """), values | {"target": dataset}).mappings().one_or_none()
        if row is None:
            row = locked(connection, online_rules, online_rules.c.rule_id, rule_id, context)
            match = connection.execute(text("""
                SELECT 1 FROM harness.online_eval_rule
                WHERE (environment_id,organization_id,rule_id,application_id,target_dataset_id,
                    sample_rate_pct,daily_token_budget,minimum_score) =
                    (:environment,:organization,:rule,:application,:target,
                     :sample_rate,:budget,:minimum)
            """), values | {"target": dataset}).scalar_one_or_none()
            if match is None:
                reject(409, "IDEMPOTENCY_CONFLICT", "在线评估规则参数与原请求不同")
        return view(OnlineEvalRule, row)


def reserve_assessment_tokens(
    connection: Connection, context: TrustedExecutionContext, rule_id: UUID,
    run_id: UUID, maximum_tokens: int, accounting_day: date,
) -> bool:
    if context.action != "harness.eval.reserve" or context.resource_id != rule_id:
        raise PermissionError("当前授权不能占用该评估规则的预算")
    if maximum_tokens <= 0:
        raise ValueError("评估必须预先声明正数 Token 上限")

    set_scope(connection, RunScope(context.environment_id, context.organization_id, run_id))
    rule = locked(connection, online_rules, online_rules.c.rule_id, rule_id, context)
    if accounting_day < rule["budget_day"]:
        raise ValueError("记账日期早于该评估规则的当前日期")
    if not rule["enabled"]:
        return False
    draw = int.from_bytes(sha256(rule_id.bytes + run_id.bytes).digest()[:8]) % 100
    if draw >= rule["sample_rate_pct"]:
        return False
    used = rule["used_tokens_today"] if rule["budget_day"] == accounting_day else 0
    exceeded = used + maximum_tokens > rule["daily_token_budget"]
    connection.execute(update(online_rules).where(
        scope_filter(online_rules, context), online_rules.c.rule_id == rule_id,
    ).values(
        budget_day=accounting_day,
        used_tokens_today=used if exceeded else used + maximum_tokens,
        enabled=not exceeded,
        version=rule["version"] + int(exceeded),
    ))
    return not exceeded


def enqueue_online_evaluations(
    connection: Connection, scope: RunScope, snapshot: TrajectorySnapshot, application_id: UUID,
) -> None:
    values = {**scope.parameters(), "application_id": application_id}
    rules = connection.execute(text("""
        SELECT rule_id,version FROM harness.online_eval_rule
        WHERE (environment_id,organization_id,application_id) =
            (:environment_id,:organization_id,:application_id)
          AND enabled AND target_dataset_id IS NOT NULL
    """), values)
    for rule in rules:
        task = uuid5(snapshot.snapshot_id, str(rule.rule_id))
        task_values = {
            **values, "task": task, "snapshot": snapshot.snapshot_id, "rule_id": rule.rule_id,
            "version": rule.version, "topic": ONLINE_EVAL_TOPIC,
        }
        connection.execute(text("""
            INSERT INTO harness.online_eval_task (
                environment_id,organization_id,task_id,snapshot_id,rule_id,rule_version
            ) VALUES (:environment_id,:organization_id,:task,:snapshot,:rule_id,:version)
        """), task_values)
        connection.execute(text("""
            INSERT INTO runtime.outbox (
                environment_id,organization_id,event_id,aggregate_id,aggregate_version,
                event_type,schema_version,payload_ref
            ) VALUES (:environment_id,:organization_id,:task,:task,1,:topic,'1.0.0',:task)
        """), task_values)


class OnlineEvaluationWorker:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def run_once(self, context: TrustedExecutionContext) -> bool:
        if context.action != "harness.eval.consume":
            raise PermissionError("在线评估需要当前服务授权")
        with scoped_transaction(self.engine, context) as connection:
            values = {
                "environment": context.environment_id, "organization": context.organization_id,
                "topic": ONLINE_EVAL_TOPIC,
            }
            job = connection.execute(text("""
                SELECT o.event_id,t.task_id,t.rule_id,t.rule_version,s.snapshot_id,s.run_id,
                       s.profile_id,s.profile_revision,s.snapshot_checksum,s.final_status,
                       s.total_tokens,s.steps_summary,s.recorded_at
                FROM runtime.outbox o
                JOIN harness.online_eval_task t ON
                    (o.environment_id,o.organization_id,o.payload_ref)=
                    (t.environment_id,t.organization_id,t.task_id)
                JOIN harness.trajectory_snapshot s ON
                    (s.environment_id,s.organization_id,s.snapshot_id)=
                    (t.environment_id,t.organization_id,t.snapshot_id)
                WHERE (o.environment_id,o.organization_id,o.event_type)=
                    (:environment,:organization,:topic)
                  AND o.delivered_at IS NULL AND t.status='Pending'
                ORDER BY o.created_at,o.event_id FOR UPDATE OF o SKIP LOCKED LIMIT 1
            """), values).mappings().one_or_none()
            if job is None:
                return False
            rule = connection.execute(text("""
                SELECT target_dataset_id,minimum_score,version
                FROM harness.online_eval_rule
                WHERE (environment_id,organization_id,rule_id)=
                    (:environment,:organization,:rule)
                FOR UPDATE
            """), {**values, "rule": job["rule_id"]}).one()
            snapshot = TrajectorySnapshot.model_validate({
                **{key: job[key] for key in (
                    "snapshot_id", "run_id", "profile_id", "profile_revision",
                    "snapshot_checksum", "final_status", "total_tokens", "recorded_at",
                )},
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
                "steps": job["steps_summary"],
            })
            estimated_tokens = len(snapshot.model_dump_json().encode("utf-8"))
            reserved = rule.version == job["rule_version"] and reserve_assessment_tokens(
                connection, context.model_copy(update={
                    "action": "harness.eval.reserve", "resource_id": job["rule_id"],
                }), job["rule_id"], job["run_id"], estimated_tokens,
                datetime.now(UTC).date(),
            )
            candidate_id = None
            score = None
            if reserved:
                score = int(snapshot.final_status is FinalStatus.Succeeded)
                if score < rule.minimum_score:
                    candidate_id = uuid5(job["task_id"], "golden-candidate")
                    preview = sanitize("\n".join(step.summary for step in snapshot.steps))
                    connection.execute(candidates.insert().values(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        candidate_id=candidate_id, source_run_id=job["run_id"], score=score,
                        sanitized_confirmed=True, sanitized_input_preview=preview[:2000],
                        expected_behavior="按发布规则完成任务并保存核验结果。",
                        target_dataset_id=rule.target_dataset_id, status="SanitizedCandidate",
                    ))
            connection.execute(text("""
                UPDATE harness.online_eval_task SET status=:status,score=:score,
                    reserved_tokens=:tokens,candidate_id=:candidate,completed_at=now()
                WHERE (environment_id,organization_id,task_id)=
                    (:environment,:organization,:task)
            """), {
                **values, "task": job["task_id"], "status": "Completed" if reserved else "Skipped",
                "score": score, "tokens": estimated_tokens if reserved else 0,
                "candidate": candidate_id,
            })
            connection.execute(text("""
                UPDATE runtime.outbox SET delivered_at=now()
                WHERE (environment_id,organization_id,event_id)=
                    (:environment,:organization,:event)
            """), {**values, "event": job["event_id"]})
            return True
