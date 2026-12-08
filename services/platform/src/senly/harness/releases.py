from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid5

from pydantic import BaseModel
from sqlalchemy import column, or_, select, table, text, update
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.governance_upgrade_models import HarnessProfileRevision, HookPolicyDefinition
from senly.contracts.quality_models import EvaluationExecutionReport, Verdict
from senly.contracts.versions import require_version_match
from senly.identity.models import TrustedExecutionContext

from .errors import reject
from .store import HarnessStore, hooks, locked, profiles, scope_filter, scoped_transaction, view

bindings = table(
    "harness_profile_binding", column("environment_id"), column("organization_id"),
    column("application_id"), column("active_profile_id"), column("canary_profile_id"),
    column("version"), schema="harness",
)


class OfflineEvaluationOption(BaseModel):
    evaluation_id: UUID
    application_id: UUID
    application_name: str
    application_revision: str
    verdict: str
    gate_eligible: bool
    completed_at: datetime


class CurrentProfileBinding(BaseModel):
    application_id: UUID
    active_profile_id: UUID
    canary_profile_id: UUID | None
    version: str


class ProfileBindingTarget(BaseModel):
    profile_id: UUID
    profile_code: str
    profile_revision: str
    offline_evaluation_id: UUID | None
    application_id: UUID | None
    application_name: str | None
    application_revision: str | None
    verdict: str | None
    completed_at: datetime | None
    authority_revoked: bool
    current_binding: CurrentProfileBinding | None


class ProfileReleases:
    def __init__(self, store: HarnessStore) -> None:
        self.engine = store.engine

    def clone(self, context: TrustedExecutionContext, profile_id: UUID, revision: str,
              key: str) -> HarnessProfileRevision:
        new_id = uuid5(profile_id, f"{context.executor_id}/clone/{key}")
        with scoped_transaction(self.engine, context) as connection:
            source = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            prior = connection.execute(select(profiles).where(
                scope_filter(profiles, context), profiles.c.profile_id == new_id,
            )).mappings().one_or_none()
            if prior is not None:
                if prior["revision"] != revision:
                    reject(409, "IDEMPOTENCY_CONFLICT", "改版请求的修订与原记录不一致")
                return view(HarnessProfileRevision, prior)
            if connection.scalar(select(profiles.c.profile_id).where(
                scope_filter(profiles, context), profiles.c.code == source["code"],
                profiles.c.revision == revision,
            )) is not None:
                reject(409, "PROFILE_REVISION_EXISTS", "当前配置编号已有该修订")
            now = datetime.now(UTC)
            row = connection.execute(profiles.insert().values(**(dict(source) | {
                "profile_id": new_id, "revision": revision, "version": 1, "status": "Draft",
                "canary_pct": 0, "offline_gate_status": "Pending",
                "offline_evaluation_id": None, "reviewed_by": None, "fixed_hook_policies": [],
                "created_at": now, "updated_at": now, "created_by": context.executor_id,
            })).returning(*profiles.c)).mappings().one()
            return view(HarnessProfileRevision, row)

    @staticmethod
    def _update(connection: Connection, context: TrustedExecutionContext,
                row: RowMapping, **changes) -> HarnessProfileRevision:
        updated = connection.execute(update(profiles).where(
            scope_filter(profiles, context), profiles.c.profile_id == row["profile_id"],
        ).values(**changes, version=row["version"] + 1, updated_at=datetime.now(UTC))
            .returning(*profiles.c)).mappings().one()
        return view(HarnessProfileRevision, updated)

    def validate(
        self, context: TrustedExecutionContext, profile_id: UUID, version: str,
        evaluation_id: UUID, *, can_read: Callable[[UUID, UUID], bool] | None = None,
    ) -> HarnessProfileRevision:
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            require_version_match(version, row["version"])
            if row["status"] != "Draft":
                reject(409, "IMMUTABLE_REVISION", "只有草稿可通过离线门禁")
            result = connection.execute(text("""
                SELECT r.report,e.snapshot->>'snapshot_sha256' AS snapshot_digest,
                       e.dependency_snapshot->>'application_id' AS application_id
                FROM quality.evaluation e JOIN quality.evaluation_result r
                    USING(environment_id,organization_id,evaluation_id)
                WHERE (environment_id,organization_id,evaluation_id) =
                    (:environment,:organization,:evaluation)
            """), {
                "environment": context.environment_id, "organization": context.organization_id,
                "evaluation": evaluation_id,
            }).one_or_none()
            if result is None:
                reject(422, "PROFILE_EVALUATION_REQUIRED", "需要当前范围已完成的离线评估")
            if can_read is not None:
                app_raw = result.application_id
                if not app_raw or not can_read(evaluation_id, UUID(str(app_raw))):
                    reject(403, "EVALUATION_SCOPE_DENIED", "当前身份无权核验该离线评估")
            report = EvaluationExecutionReport.model_validate(result.report)
            passed = (
                report.evaluation_id == evaluation_id
                and report.snapshot_sha256 == result.snapshot_digest
                and report.verdict == Verdict.Passed and all(
                sample.state.value == "Passed" for sample in report.samples
                )
            )
            policies = connection.execute(select(hooks).where(
                scope_filter(hooks, context), hooks.c.enabled.is_(True),
                or_(hooks.c.scope == "ENTERPRISE_MANDATORY",
                    hooks.c.policy_id.in_(row["hook_policy_ids"])),
            ).order_by(hooks.c.policy_id)).mappings().all()
            fixed = [
                view(HookPolicyDefinition, policy).model_dump(mode="json") for policy in policies
            ]
            if not {str(p["policy_id"]) for p in fixed}.issuperset(row["hook_policy_ids"]):
                reject(422, "PROFILE_POLICY_UNAVAILABLE", "配置引用的部分 Hook 策略不可使用")
            return self._update(
                connection, context, row, offline_evaluation_id=evaluation_id,
                offline_gate_status="Passed" if passed else "Failed",
                status="ReviewPending" if passed else "Draft", fixed_hook_policies=fixed,
            )

    def publish(self, context: TrustedExecutionContext, profile_id: UUID,
                version: str) -> HarnessProfileRevision:
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            if row["created_by"] == context.executor_id:
                reject(403, "SELF_APPROVAL_DENIED", "提交人不能审核自己的配置修订")
            require_version_match(version, row["version"])
            if (row["status"], row["offline_gate_status"]) != ("ReviewPending", "Passed"):
                reject(422, "PROFILE_OFFLINE_GATE_REQUIRED", "完成离线门禁后才可审核发布")
            if row["offline_evaluation_id"] is None:
                reject(422, "PROFILE_EVALUATION_REQUIRED", "当前修订缺少关联的离线报告")
            return self._update(
                connection, context, row, status="Published", reviewed_by=context.executor_id,
            )

    def bind(self, context: TrustedExecutionContext, profile_id: UUID, version: str,
             application_id: UUID, *, canary: bool) -> HarnessProfileRevision:
        with scoped_transaction(self.engine, context) as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                               {"key": f"harness:{context.organization_id}:{application_id}"})
            row = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            require_version_match(version, row["version"])
            state = "Canary" if canary else "Active"
            if (row["status"] not in {"Published", state} or row["offline_gate_status"] != "Passed"
                    or row["reviewed_by"] is None):
                reject(422, "PROFILE_NOT_RELEASED", "应用需要门禁通过且已独立签核的修订")
            evaluated_application = connection.execute(text("""
                SELECT dependency_snapshot->>'application_id' FROM quality.evaluation
                WHERE (environment_id,organization_id,evaluation_id)=
                    (:environment,:organization,:evaluation)
            """), {
                "environment": context.environment_id, "organization": context.organization_id,
                "evaluation": row["offline_evaluation_id"],
            }).scalar_one_or_none()
            if evaluated_application != str(application_id):
                reject(422, "PROFILE_EVALUATION_SCOPE_CHANGED", "离线评估需要针对本应用")
            condition = (
                scope_filter(bindings, context), bindings.c.application_id == application_id,
            )
            bound = connection.execute(select(bindings).where(*condition)).mappings().one_or_none()
            if canary:
                if bound is None or bound["active_profile_id"] == profile_id:
                    reject(422, "HARNESS_ACTIVE_REQUIRED", "灰度需要另一个生效的配置修订")
                active = connection.execute(select(profiles.c.code).where(
                    scope_filter(profiles, context),
                    profiles.c.profile_id == bound["active_profile_id"],
                )).scalar_one()
                if active != row["code"]:
                    reject(422, "HARNESS_CANARY_INVALID", "灰度修订需要相同配置编号")
            if bound is None:
                connection.execute(bindings.insert().values(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    application_id=application_id, active_profile_id=profile_id,
                ))
            else:
                changes = {"canary_profile_id": profile_id} if canary else {
                    "active_profile_id": profile_id, "canary_profile_id": None,
                }
                connection.execute(update(bindings).where(*condition).values(
                    **changes, version=bound["version"] + 1,
                ))
            return self._update(connection, context, row, status=state)

    def rollback(self, context: TrustedExecutionContext, profile_id: UUID,
                 version: str) -> HarnessProfileRevision:
        with scoped_transaction(self.engine, context) as connection:
            row = locked(connection, profiles, profiles.c.profile_id, profile_id, context)
            require_version_match(version, row["version"])
            if row["status"] != "Canary":
                reject(409, "HARNESS_CANARY_REQUIRED", "当前修订没有灰度可回滚")
            connection.execute(update(bindings).where(
                scope_filter(bindings, context), bindings.c.canary_profile_id == profile_id,
            ).values(canary_profile_id=None, version=bindings.c.version + 1))
            return self._update(connection, context, row, status="Published", canary_pct=0)

    def list_offline_evaluations(
        self, context: TrustedExecutionContext, *, query: str = "",
        can_read: Callable[[UUID, UUID], bool],
    ) -> list[OfflineEvaluationOption]:
        needle = query.strip().lower()
        with scoped_transaction(self.engine, context) as connection:
            rows = connection.execute(text("""
                SELECT e.evaluation_id,
                       e.dependency_snapshot->>'application_id' AS application_id,
                       e.dependency_snapshot->>'revision' AS application_revision,
                       e.snapshot->>'snapshot_sha256' AS snapshot_digest,
                       r.report,
                       rev.name AS application_name
                FROM quality.evaluation e
                JOIN quality.evaluation_result r
                  USING (environment_id, organization_id, evaluation_id)
                JOIN catalog.application app
                  ON app.environment_id = e.environment_id
                 AND app.organization_id = e.organization_id
                 AND app.application_id = (e.dependency_snapshot->>'application_id')::uuid
                JOIN catalog.application_revision rev
                  ON rev.environment_id = app.environment_id
                 AND rev.organization_id = app.organization_id
                 AND rev.application_id = app.application_id
                 AND rev.revision = app.version
                WHERE e.environment_id = :environment
                  AND e.organization_id = :organization
            """), {
                "environment": context.environment_id,
                "organization": context.organization_id,
            }).mappings().all()
            options: list[OfflineEvaluationOption] = []
            for row in rows:
                app_raw = row["application_id"]
                if not app_raw:
                    continue
                eval_id = row["evaluation_id"]
                app_id = UUID(str(app_raw))
                if not can_read(eval_id, app_id):
                    continue
                report = EvaluationExecutionReport.model_validate(row["report"])
                app_name = str(row["application_name"])
                if needle and not (
                    needle in app_name.lower()
                    or needle in str(eval_id).lower()
                    or needle in str(app_id).lower()
                ):
                    continue
                eligible = (
                    report.evaluation_id == eval_id
                    and report.snapshot_sha256 == row["snapshot_digest"]
                    and report.verdict == Verdict.Passed
                    and all(sample.state.value == "Passed" for sample in report.samples)
                )
                options.append(OfflineEvaluationOption(
                    evaluation_id=eval_id,
                    application_id=app_id,
                    application_name=app_name,
                    application_revision=str(row["application_revision"] or ""),
                    verdict=report.verdict.value,
                    gate_eligible=eligible,
                    completed_at=report.completed_at,
                ))
            options.sort(key=lambda item: item.completed_at, reverse=True)
            return options

    def binding_target(
        self, context: TrustedExecutionContext, profile_id: UUID, *,
        can_read: Callable[[UUID, UUID], bool],
    ) -> ProfileBindingTarget:
        with scoped_transaction(self.engine, context) as connection:
            row = connection.execute(select(profiles).where(
                scope_filter(profiles, context), profiles.c.profile_id == profile_id,
            )).mappings().one_or_none()
            if row is None:
                reject(404, "HARNESS_RESOURCE_UNAVAILABLE", "当前范围没有对应 Harness 记录")
            eval_id = row["offline_evaluation_id"]
            if eval_id is None:
                return ProfileBindingTarget(
                    profile_id=row["profile_id"],
                    profile_code=str(row["code"]),
                    profile_revision=str(row["revision"]),
                    offline_evaluation_id=None,
                    application_id=None,
                    application_name=None,
                    application_revision=None,
                    verdict=None,
                    completed_at=None,
                    authority_revoked=False,
                    current_binding=None,
                )
            eval_row = connection.execute(text("""
                SELECT e.evaluation_id,
                       e.dependency_snapshot->>'application_id' AS application_id,
                       e.dependency_snapshot->>'revision' AS application_revision,
                       r.report,
                       rev.name AS application_name
                FROM quality.evaluation e
                JOIN quality.evaluation_result r
                  USING (environment_id, organization_id, evaluation_id)
                JOIN catalog.application app
                  ON app.environment_id = e.environment_id
                 AND app.organization_id = e.organization_id
                 AND app.application_id = (e.dependency_snapshot->>'application_id')::uuid
                JOIN catalog.application_revision rev
                  ON rev.environment_id = app.environment_id
                 AND rev.organization_id = app.organization_id
                 AND rev.application_id = app.application_id
                 AND rev.revision = app.version
                WHERE e.environment_id = :environment
                  AND e.organization_id = :organization
                  AND e.evaluation_id = :evaluation
            """), {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "evaluation": eval_id,
            }).mappings().one_or_none()
            if eval_row is None or not eval_row["application_id"]:
                return ProfileBindingTarget(
                    profile_id=row["profile_id"],
                    profile_code=str(row["code"]),
                    profile_revision=str(row["revision"]),
                    offline_evaluation_id=eval_id,
                    application_id=None,
                    application_name=None,
                    application_revision=None,
                    verdict=None,
                    completed_at=None,
                    authority_revoked=True,
                    current_binding=None,
                )
            app_id = UUID(str(eval_row["application_id"]))
            if not can_read(eval_id, app_id):
                return ProfileBindingTarget(
                    profile_id=row["profile_id"],
                    profile_code=str(row["code"]),
                    profile_revision=str(row["revision"]),
                    offline_evaluation_id=eval_id,
                    application_id=None,
                    application_name=None,
                    application_revision=None,
                    verdict=None,
                    completed_at=None,
                    authority_revoked=True,
                    current_binding=None,
                )
            report = EvaluationExecutionReport.model_validate(eval_row["report"])
            bound = connection.execute(select(bindings).where(
                scope_filter(bindings, context), bindings.c.application_id == app_id,
            )).mappings().one_or_none()
            current_binding = (
                CurrentProfileBinding(
                    application_id=bound["application_id"],
                    active_profile_id=bound["active_profile_id"],
                    canary_profile_id=bound["canary_profile_id"],
                    version=str(bound["version"]),
                )
                if bound is not None else None
            )
            return ProfileBindingTarget(
                profile_id=row["profile_id"],
                profile_code=str(row["code"]),
                profile_revision=str(row["revision"]),
                offline_evaluation_id=eval_id,
                application_id=app_id,
                application_name=str(eval_row["application_name"]),
                application_revision=str(eval_row["application_revision"] or ""),
                verdict=report.verdict.value,
                completed_at=report.completed_at,
                authority_revoked=False,
                current_binding=current_binding,
            )
