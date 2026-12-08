from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from senly.assets.revisions import AssetService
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
    TrajectoryReplayDiff,
    TrajectoryReplayRequest,
    TrajectorySnapshot,
)
from senly.contracts.versions import quoted_version, require_version, require_version_match
from senly.identity.models import AccessRequest, TrustedExecutionContext

from .evaluation import configure_online_rule
from .isolation import SimulatedSandboxJobs
from .releases import OfflineEvaluationOption, ProfileBindingTarget, ProfileReleases
from .replay import replay_profile
from .review import CandidateDecisionInput, decide_candidate
from .store import (
    HarnessStore,
    candidates,
    online_rules,
    profiles,
    sandbox_jobs,
    sandboxes,
    trajectories,
)

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
Version = Annotated[str, Depends(require_version)]
CommandKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128,
                                   pattern=r"\S")]
COLLECTION = UUID(int=0)


class ToggleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
    enabled: StrictBool


class ProfileCloneInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: Annotated[str, Field(min_length=1, max_length=64)]


class OfflineGateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: UUID


class ProfileBindingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: UUID
    canary: StrictBool


class OnlineRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: UUID
    dataset_version: UUID
    sample_rate_pct: Annotated[int, Field(ge=1, le=100)]
    daily_token_budget: Annotated[int, Field(ge=1000)]
    minimum_score: Annotated[float, Field(ge=0, le=1)]


def harness_routes(
    store: HarnessStore, authorize: Authorize, *,
    sandbox_executor: SimulatedSandboxJobs | None = None,
    review_assets: AssetService | None = None,
    can_read_evaluation: Callable[[Request, TrustedExecutionContext, UUID, UUID], bool]
    | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/harness", tags=["Harness"])
    releases = ProfileReleases(store)

    def read_access(request: Request) -> TrustedExecutionContext:
        return authorize(request, COLLECTION, "harness.read")

    def evaluation_reader(
        request: Request, context: TrustedExecutionContext,
    ) -> Callable[[UUID, UUID], bool]:
        if can_read_evaluation is not None:
            return lambda eval_id, app_id: can_read_evaluation(request, context, eval_id, app_id)
        identity_service = getattr(request.app.state, "identity_service", None)
        if identity_service is None:
            return lambda _eval_id, _app_id: False
        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
            if scheme and token else None
        )
        authenticated = identity_service.authenticate(request, credentials)
        current = identity_service.read_current(authenticated)

        def check(eval_id: UUID, app_id: UUID) -> bool:
            for resource, action in ((eval_id, "evaluation.read"), (app_id, "application.read")):
                decision = identity_service.check_authorization(
                    current,
                    AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=resource,
                        action=action,
                        purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ),
                    identity_service.store.read_identity,
                )
                if not isinstance(decision, TrustedExecutionContext):
                    return False
            return True

        return check

    @router.get("/profiles")
    def profile_list(request: Request) -> list[HarnessProfileRevision]:
        return store.records(
            profiles, read_access(request), HarnessProfileRevision, profiles.c.updated_at.desc(),
        )

    @router.get("/offline-evaluations")
    def offline_evaluation_list(request: Request, q: str = "") -> list[OfflineEvaluationOption]:
        context = read_access(request)
        return releases.list_offline_evaluations(
            context, query=q, can_read=evaluation_reader(request, context),
        )

    @router.get("/profiles/{profile_id}/binding-target")
    def profile_binding_target(profile_id: UUID, request: Request) -> ProfileBindingTarget:
        context = read_access(request)
        return releases.binding_target(
            context, profile_id, can_read=evaluation_reader(request, context),
        )

    @router.patch("/profiles/{profile_id}")
    def update_profile(profile_id: UUID, body: HarnessProfilePatchInput, response: Response,
                       request: Request, version: Version) -> HarnessProfileRevision:
        context = authorize(request, profile_id, "harness.profile.write")
        profile = store.patch_profile(context, profile_id, version, body)
        response.headers["ETag"] = quoted_version(profile.version)
        return profile

    @router.post("/profiles/{profile_id}/clone", status_code=201)
    def clone_profile(profile_id: UUID, body: ProfileCloneInput, request: Request,
                      key: CommandKey) -> HarnessProfileRevision:
        context = authorize(request, profile_id, "harness.profile.write")
        return releases.clone(context, profile_id, body.revision, key)

    @router.post("/profiles/{profile_id}/validate")
    def validate_profile(profile_id: UUID, body: OfflineGateInput, request: Request,
                         version: Version, _key: CommandKey) -> HarnessProfileRevision:
        context = authorize(request, profile_id, "harness.profile.write")
        return releases.validate(
            context, profile_id, version, body.evaluation_id,
            can_read=evaluation_reader(request, context),
        )

    @router.post("/profiles/{profile_id}/publish")
    def publish_profile(profile_id: UUID, request: Request, version: Version,
                        _key: CommandKey) -> HarnessProfileRevision:
        context = authorize(request, profile_id, "harness.profile.publish")
        return releases.publish(context, profile_id, version)

    @router.post("/profiles/{profile_id}/bind")
    def bind_profile(profile_id: UUID, body: ProfileBindingInput, request: Request,
                     version: Version, _key: CommandKey) -> HarnessProfileRevision:
        context = authorize(request, body.application_id, "harness.profile.bind")
        return releases.bind(context, profile_id, version, body.application_id, canary=body.canary)

    @router.post("/profiles/{profile_id}/rollback")
    def rollback_profile(profile_id: UUID, request: Request, version: Version,
                         _key: CommandKey) -> HarnessProfileRevision:
        context = authorize(request, profile_id, "harness.profile.bind")
        return releases.rollback(context, profile_id, version)

    @router.get("/hooks")
    def hook_list(mount_point: HookMountPoint, request: Request) -> list[HookPolicyDefinition]:
        return store.hook_rules(read_access(request), mount_point)

    @router.get("/hooks/audit")
    def hook_history(request: Request, decision: HookDecision | None = None,
                     run_id: UUID | None = None) -> list[HookDecisionRecord]:
        return store.hook_history(read_access(request), decision=decision, run_id=run_id)

    def update_hook(policy_id: UUID, body: ToggleInput, response: Response, request: Request,
                    version: str, permission: str) -> HookPolicyDefinition:
        require_version_match(version, body.expected_version)
        context = authorize(request, policy_id, permission)
        rule = store.toggle_hook(context, policy_id, version, body.enabled)
        response.headers["ETag"] = quoted_version(rule.version)
        return rule

    @router.patch("/hooks/{policy_id}")
    def toggle_hook(policy_id: UUID, body: ToggleInput, response: Response,
                    request: Request, version: Version) -> HookPolicyDefinition:
        return update_hook(policy_id, body, response, request, version, "harness.hook.manage")

    @router.patch("/hooks/{policy_id}/mandatory")
    def toggle_mandatory_hook(policy_id: UUID, body: ToggleInput, response: Response,
                              request: Request, version: Version) -> HookPolicyDefinition:
        return update_hook(
            policy_id, body, response, request, version, "harness.hook.mandatory.manage",
        )

    @router.get("/sandboxes")
    def sandbox_list(request: Request) -> list[SandboxProfileDefinition]:
        return store.records(
            sandboxes, read_access(request), SandboxProfileDefinition, sandboxes.c.code,
        )

    @router.get("/sandboxes/runs")
    def sandbox_history(request: Request) -> list[SandboxExecutionRecord]:
        return store.records(sandbox_jobs, read_access(request), SandboxExecutionRecord,
                             sandbox_jobs.c.started_at.desc())

    if sandbox_executor is not None:
        executor = sandbox_executor

        @router.post("/sandboxes/runs/{job_id}/reclaim")
        def sandbox_reclaim(job_id: UUID, request: Request) -> SandboxExecutionRecord:
            return executor.reclaim(authorize(request, job_id, "harness.sandbox.reclaim"), job_id)

    @router.get("/trajectories")
    def trajectory_list(request: Request) -> list[TrajectorySnapshot]:
        return store.records(trajectories, read_access(request), TrajectorySnapshot,
                             trajectories.c.recorded_at.desc())

    @router.post("/trajectories/{snapshot_id}/replay")
    def replay(snapshot_id: UUID, body: TrajectoryReplayRequest, request: Request,
               _key: CommandKey) -> TrajectoryReplayDiff:
        return replay_profile(store, read_access(request), snapshot_id, body)

    @router.get("/online-evals")
    def online_eval_list(request: Request) -> list[OnlineEvalRule]:
        return store.records(
            online_rules, read_access(request), OnlineEvalRule, online_rules.c.rule_id,
        )

    @router.post("/online-evals", status_code=201)
    def create_online_rule(body: OnlineRuleInput, request: Request,
                           key: CommandKey) -> OnlineEvalRule:
        context = authorize(request, body.application_id, "harness.eval.manage")
        return configure_online_rule(
            store.engine, context, body.application_id, body.dataset_version,
            body.sample_rate_pct, body.daily_token_budget, body.minimum_score, key,
        )

    @router.patch("/eval/rules/{rule_id}")
    @router.patch("/online-evals/{rule_id}")
    def toggle_sampling(rule_id: UUID, body: ToggleInput, response: Response, request: Request,
                        version: Version) -> OnlineEvalRule:
        require_version_match(version, body.expected_version)
        context = authorize(request, rule_id, "harness.eval.manage")
        rule = store.set_sampling(context, rule_id, version, body.enabled)
        response.headers["ETag"] = quoted_version(rule.version)
        return rule

    @router.get("/golden-candidates")
    def golden_candidate_list(request: Request) -> list[GoldenSampleCandidate]:
        context = authorize(request, COLLECTION, "harness.eval.review")
        return store.records(candidates, context, GoldenSampleCandidate, candidates.c.candidate_id)

    @router.post("/eval/candidates/{candidate_id}/decision")
    def review_candidate(candidate_id: UUID, body: CandidateDecisionInput, request: Request,
                         version: Version, key: CommandKey) -> GoldenSampleCandidate:
        context = authorize(request, candidate_id, "harness.eval.review")
        if review_assets is None:
            from .errors import reject

            reject(503, "HARNESS_REVIEW_UNAVAILABLE", "当前服务没有配置评估集服务")
        return decide_candidate(review_assets, context, candidate_id, version, body, key)

    return router
