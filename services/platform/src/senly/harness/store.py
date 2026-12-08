from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, column, select, table, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import ColumnElement, TableClause
from sqlalchemy.types import NullType

from senly.contracts.governance_upgrade_models import (
    GoldenSampleCandidate,
    HarnessProfilePatchInput,
    HarnessProfileRevision,
    HookDecision,
    HookDecisionRecord,
    HookMountPoint,
    HookPolicyDefinition,
    OnlineEvalRule,
    SandboxExecutionRecord,
    SandboxProfileDefinition,
    TrajectorySnapshot,
)
from senly.contracts.versions import require_version_match
from senly.identity.models import TrustedExecutionContext
from senly.runtime.results import RunScope, set_scope

from .errors import reject
from .hooks import compile_ast
from .profiles import profile_patch


def _relation(name: str, fields: type[BaseModel], *, renamed: dict[str, str] | None = None,
              omitted: frozenset[str] = frozenset(), additional: tuple[str, ...] = (),
              documents: frozenset[str] = frozenset()) -> TableClause:
    names = [name for name in fields.model_fields if name not in omitted]
    if renamed:
        names = [renamed.get(name, name) for name in names]
    columns = [column(name, JSONB() if name in documents else NullType())
               for name in (*names, *additional)]
    return table(name, *columns, schema="harness")


profiles = _relation(
    "profile_revision", HarnessProfileRevision, omitted=frozenset({"bound_application_count"}),
    additional=("offline_evaluation_id", "reviewed_by", "fixed_hook_policies"),
    documents=frozenset({"hook_policy_ids", "fixed_hook_policies"}),
)
hooks = _relation("hook_policy", HookPolicyDefinition, renamed={"ast": "ast_json"},
                  documents=frozenset({"ast_json"}))
hook_decisions = _relation(
    "hook_decision_record", HookDecisionRecord,
    additional=("replay_facts",), documents=frozenset({"replay_facts"}),
)
sandboxes = _relation("sandbox_profile", SandboxProfileDefinition)
sandbox_jobs = _relation("sandbox_execution_record", SandboxExecutionRecord)
trajectories = _relation(
    "trajectory_snapshot", TrajectorySnapshot, renamed={"steps": "steps_summary"},
    documents=frozenset({"steps_summary"}),
)
online_rules = _relation("online_eval_rule", OnlineEvalRule, additional=("budget_day",))
candidates = _relation(
    "golden_sample_candidate", GoldenSampleCandidate, additional=("reviewer_id",),
)


@contextmanager
def scoped_transaction(engine: Engine, context: TrustedExecutionContext) -> Generator[Connection]:
    with engine.begin() as connection:
        scope = RunScope(context.environment_id, context.organization_id, context.resource_id)
        set_scope(connection, scope)
        yield connection


def scope_filter(relation: TableClause, context: TrustedExecutionContext) -> ColumnElement[bool]:
    environment = relation.c.environment_id == context.environment_id
    if "organization_id" in relation.c:
        return and_(environment, relation.c.organization_id == context.organization_id)
    return environment


def view[T: BaseModel](model: type[T], row: RowMapping) -> T:
    document = dict(row)
    if "version" in document:
        document["version"] = str(document["version"])
    if model is HarnessProfileRevision:
        for name in ("offline_evaluation_id", "reviewed_by", "fixed_hook_policies"):
            document.pop(name, None)
        document["bound_application_count"] = 0
    if model is HookPolicyDefinition:
        document["ast"] = document.pop("ast_json")
    if model is HookDecisionRecord:
        document.pop("replay_facts", None)
        if document["policy_version"] is not None:
            document["policy_version"] = str(document["policy_version"])
    if model is TrajectorySnapshot:
        document["steps"] = document.pop("steps_summary")
    if model is GoldenSampleCandidate:
        document.pop("reviewer_id", None)
        document["score"] = str(document["score"])
    if model is OnlineEvalRule:
        document.pop("target_dataset_id", None)
        document.pop("minimum_score", None)
        if document.pop("budget_day") != datetime.now(UTC).date():
            document["used_tokens_today"] = 0
    return model.model_validate(document)


def locked(
    connection: Connection, relation: TableClause, key_column: ColumnElement[UUID],
    key: UUID, context: TrustedExecutionContext,
) -> RowMapping:
    row = connection.execute(select(relation).where(
        scope_filter(relation, context), key_column == key,
    ).with_for_update()).mappings().one_or_none()
    if row is None:
        reject(404, "HARNESS_RESOURCE_UNAVAILABLE", "当前范围没有对应 Harness 记录")
    return row


class HarnessStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def records[T: BaseModel](
        self, relation: TableClause, context: TrustedExecutionContext, model: type[T],
        order_by: ColumnElement[object], *filters: ColumnElement[bool],
    ) -> list[T]:
        with scoped_transaction(self.engine, context) as connection:
            rows = connection.execute(select(relation).where(
                scope_filter(relation, context), *filters,
            ).order_by(order_by).limit(200)).mappings()
            return [view(model, row) for row in rows]

    def patch_profile(self, context: TrustedExecutionContext, profile_id: UUID, version: str,
                      body: HarnessProfilePatchInput) -> HarnessProfileRevision:
        require_version_match(version, body.expected_version)
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            require_version_match(version, row["version"])
            changes = profile_patch(view(HarnessProfileRevision, row).status, body)
            sandbox_id = changes.get("sandbox_profile_id")
            if isinstance(sandbox_id, UUID):
                sandbox = locked(connection, sandboxes, sandboxes.c.sandbox_profile_id,
                                 sandbox_id, context)
                if not sandbox["enabled"]:
                    reject(422, "SANDBOX_PROFILE_DISABLED", "请选择已启用的隔离配置")
            if row["status"] == "Draft":
                changes["offline_gate_status"] = "Pending"
                changes["offline_evaluation_id"] = None
                changes["fixed_hook_policies"] = []
            updated = connection.execute(update(profiles).where(
                scope_filter(profiles, context), profiles.c.profile_id == profile_id,
            ).values(
                **changes, updated_at=datetime.now(UTC), version=row["version"] + 1,
            ).returning(*profiles.c)).mappings().one()
            return view(HarnessProfileRevision, updated)

    def hook_history(
        self, context: TrustedExecutionContext, *, decision: HookDecision | None = None,
        run_id: UUID | None = None,
    ) -> list[HookDecisionRecord]:
        filters: list[ColumnElement[bool]] = []
        if decision is not None:
            filters.append(hook_decisions.c.decision == decision.value)
        if run_id is not None:
            filters.append(hook_decisions.c.run_id == run_id)
        return self.records(hook_decisions, context, HookDecisionRecord,
                            hook_decisions.c.recorded_at.desc(), *filters)

    def hook_rules(self, context: TrustedExecutionContext,
                   point: HookMountPoint) -> list[HookPolicyDefinition]:
        return self.records(hooks, context, HookPolicyDefinition, hooks.c.priority,
                            hooks.c.mount_point == point.value)

    def toggle_hook(self, context: TrustedExecutionContext, policy_id: UUID, version: str,
                    enabled: bool) -> HookPolicyDefinition:
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, hooks, hooks.c.policy_id, policy_id, context)
            if row["mandatory"] and context.action != "harness.hook.mandatory.manage":
                reject(403, "MANDATORY_HOOK_WRITE_DENIED", "企业强制规则需要治理权限")
            require_version_match(version, row["version"])
            if enabled == row["enabled"]:
                return view(HookPolicyDefinition, row)
            if enabled:
                self._check_hook_enable(connection, context, row)
            updated = connection.execute(update(hooks).where(
                scope_filter(hooks, context), hooks.c.policy_id == policy_id,
            ).values(
                enabled=enabled, version=row["version"] + 1, updated_at=datetime.now(UTC),
            ).returning(*hooks.c)).mappings().one()
            return view(HookPolicyDefinition, updated)

    def _check_hook_enable(
        self, connection: Connection, context: TrustedExecutionContext, current: RowMapping,
    ) -> None:
        compile_ast(current["ast_json"])
        if current["decision"] == "Allow" and current["scope"] != "ENTERPRISE_MANDATORY":
            conflict = connection.execute(select(hooks.c.code).where(
                scope_filter(hooks, context), hooks.c.enabled.is_(True),
                hooks.c.mount_point == current["mount_point"], hooks.c.decision == "Deny",
                hooks.c.scope == "ENTERPRISE_MANDATORY", hooks.c.ast_json == current["ast_json"],
            ).order_by(hooks.c.code).limit(1)).scalar_one_or_none()
            if conflict is not None:
                reject(422, "HOOK_POLICY_CONFLICT", f"规则与企业强制底线 {conflict} 冲突")

    def set_sampling(self, context: TrustedExecutionContext, rule_id: UUID, version: str,
                     enabled: bool) -> OnlineEvalRule:
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, online_rules, online_rules.c.rule_id, rule_id, context)
            require_version_match(version, row["version"])
            if enabled == row["enabled"]:
                return view(OnlineEvalRule, row)
            if enabled and row["budget_day"] == datetime.now(UTC).date() and (
                row["used_tokens_today"] >= row["daily_token_budget"]
            ):
                reject(409, "DAILY_TOKEN_BUDGET_EXHAUSTED", "当日评估预算已经用完")
            updated = connection.execute(update(online_rules).where(
                scope_filter(online_rules, context), online_rules.c.rule_id == rule_id,
            ).values(
                enabled=enabled, version=row["version"] + 1,
            ).returning(*online_rules.c)).mappings().one()
            return view(OnlineEvalRule, updated)
