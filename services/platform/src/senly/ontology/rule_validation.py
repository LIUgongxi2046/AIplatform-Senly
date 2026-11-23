from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Self
from uuid import UUID, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService
from senly.contracts.data_models import (
    DataCheckResult,
    DataCheckState,
    DataResourceKind,
    DataValidateInput,
    DataValidationResult,
    DataValidationState,
    RuleValidationProfile,
    RuleValidationSampleSet,
    RuleValidationWorkInput,
)
from senly.contracts.models import Authority, BusinessState, CreateRunRequest, RunInput3
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore

QUEUE = "rule-validation"
WORK_SCHEMA = "urn:senly:lld:data:1.0.0#/$defs/RuleValidationWorkInput"
RESULT_SCHEMA = "urn:senly:lld:data:1.0.0#/$defs/DataValidationResult"
COMPLETION = "urn:senly:rule-validation:completion"


class RuleValidationManifest(SimulatedManifestProvider):
    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != COMPLETION:
            return False
        return connection.scalar(text("""
            SELECT EXISTS (
                SELECT FROM ontology.rule_validation_request q
                JOIN ontology.rule_validation_result v
                  USING (environment_id,organization_id,operation_id,run_id,step_id)
                JOIN runtime.step s USING (environment_id,organization_id,run_id,step_id)
                JOIN runtime.result r
                  ON (r.environment_id,r.organization_id,r.run_id,r.result_ref) =
                     (v.environment_id,v.organization_id,v.run_id,v.result_ref)
                WHERE q.environment_id=:environment_id AND q.organization_id=:organization_id
                  AND q.run_id=:run_id AND s.status='Succeeded' AND s.result_ref=v.result_ref
                  AND r.object_id=s.step_id AND r.schema_id=:schema
                  AND r.resource_type='step_output'
                  AND r.content->>'state' IN ('Passed','Failed')
            )
        """), {**scope.parameters(), "schema": RESULT_SCHEMA}) is True

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission:
        admission = self.admissions.get(request.manifest_id)
        work = RuleValidationWorkInput.model_validate(request.input.variables)
        if (
            admission is None
            or request.application_id != admission.application_id
            or context.action != "business_rule.validate"
            or context.resource_id != work.rule_id
            or context.purpose != request.purpose
            or request.input.resource_ids
            or request.input.source_event_id is not None
            or request.context_grant_id is not None
        ):
            raise PermissionError("验证发布与当前规则或受理授权不一致")
        return admission


@dataclass(frozen=True)
class RuleValidationScheduler:
    assets: AssetService
    runs: RunService
    application_id: UUID
    manifest_id: UUID
    deadline: timedelta

    @classmethod
    def simulated(
        cls,
        engine: Engine,
        assets: AssetService,
        organization: UUID,
        *,
        deadline: timedelta = timedelta(minutes=5),
    ) -> Self:
        if deadline <= timedelta(0):
            raise ValueError("规则核验期限必须大于零")
        application = uuid5(organization, QUEUE)
        manifest = uuid5(application, "manifest-v1")
        admission = Admission(
            application_id=application,
            manifest_id=manifest,
            input_schema_ref=WORK_SCHEMA,
            completion_rule_ref=COMPLETION,
            nodes=(NodeDefinition(QUEUE, queue=QUEUE),),
            business_state=BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="规则验证没有来源写入",
            ),
        )
        results = ResultStore(assets.schemas.for_resource("urn:senly:lld:shared:1.0.0"), {
            "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
            RESULT_SCHEMA: "1.0.0",
        })
        runs = RunService(
            StreamStore(engine, results, timedelta(hours=1)),
            RuleValidationManifest({manifest: admission}), mode="SIMULATED",
        )
        return cls(assets, runs, application, manifest, deadline)

    def schedule(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        command: DataValidateInput,
        definition_sha256: str,
        operation_id: UUID,
    ) -> tuple[DataValidationResult, UUID, UUID]:
        profile_authority = self.assets.authorize(
            connection, context, command.profile_id, "asset_revision.read"
        )
        profile = self.assets.read_published_in_transaction(
            connection, profile_authority, command.profile_id, "RULE_VALIDATION_PROFILE"
        )
        definition = RuleValidationProfile.model_validate(profile.content.content)
        if (
            definition.rule_id != context.resource_id
            or definition.rule_revision != command.revision
            or definition.definition_sha256 != definition_sha256
            or definition.sample_set_ref != command.sample_set_ref
            or definition.purpose != context.purpose
        ):
            raise AssetFailure(
                409, "RULE_VALIDATION_INPUT_CHANGED", "验证配置与当前规则或样本不一致"
            )
        sample_authority = self.assets.authorize(
            connection, context, command.sample_set_ref, "asset_revision.read"
        )
        sample = self.assets.read_published_in_transaction(
            connection, sample_authority, command.sample_set_ref, "RULE_VALIDATION_SAMPLE_SET"
        )
        inputs = RuleValidationWorkInput(
            rule_id=context.resource_id,
            request=command,
            definition_sha256=definition_sha256,
            profile_revision=profile.revision.revision,
            profile_checksum=profile.content.checksum,
            sample_set_revision=sample.revision.revision,
            sample_set_checksum=sample.content.checksum,
        )
        run, job_id = self.runs.create_scheduled_in_transaction(
            connection, context,
            CreateRunRequest(
                application_id=self.application_id,
                manifest_id=self.manifest_id,
                purpose=context.purpose,
                deadline_at=datetime.now(UTC) + self.deadline,
                input=RunInput3(text="", resource_ids=[], variables=inputs.model_dump(mode="json")),
            ),
            f"rule-validation:{operation_id}", QUEUE, QUEUE,
        )
        step_id = connection.execute(text("""
            SELECT step_id FROM runtime.job
            WHERE environment_id=:env AND organization_id=:org AND run_id=:run AND job_id=:job
        """), {"env": run.environment_id, "org": run.organization_id,
               "run": run.run_id, "job": job_id}).scalar_one()
        result = DataValidationResult(
            environment_id=run.environment_id, organization_id=run.organization_id,
            resource_id=context.resource_id, resource_kind=DataResourceKind.RULE,
            revision=command.revision, profile_id=command.profile_id, run_id=run.run_id,
            source_versions=RuleValidationSampleSet.model_validate(sample.content.content).source_versions,
            state=DataValidationState.NOT_RUN,
            checks=[DataCheckResult(
                check_key=key.root, required=True, state=DataCheckState.NOT_RUN, checked_at=None,
                evidence_refs=[], not_applicable_reason=None, error=None,
            ) for key in definition.required_checks],
            consumer_set=[], impact_snapshot_ref=None, compatibility_ref=None,
            validated_at=None, error=None,
        )
        self.assets.schemas.validate_reference(RESULT_SCHEMA, result.model_dump(mode="json"))
        return result, step_id, job_id
