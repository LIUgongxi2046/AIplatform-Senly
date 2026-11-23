from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.engine import Connection

from senly.agent.verification import VERIFICATION_CHECKS
from senly.contracts.capability_models import (
    CapabilityVerificationResult,
    ModelStatus,
    ModelVerificationInput,
    ModelView,
    VerificationState,
)
from senly.contracts.models import CreateRunRequest, RunInput3
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import ModelInputError, ModelVersionConflict
from senly.model_gateway.export_authority import ExportAuthentication
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.verification_assets import read_verification_assets
from senly.model_gateway.verification_guard import VerificationGuard
from senly.runtime.service import RunService


class VerificationAuthorityWriter(Protocol):
    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        authentication: ExportAuthentication,
        request: ModelVerificationInput,
        verification_id: UUID,
        run_id: UUID,
        step_id: UUID,
        job_id: UUID,
        scope_version: str,
    ) -> None: ...


class VerificationService:
    def __init__(
        self,
        registry: ModelRegistry,
        runs: RunService,
        guard: VerificationGuard,
        authority_writer: VerificationAuthorityWriter,
        scope_guard: Callable[
            [Connection, TrustedExecutionContext, ExportAuthentication, UUID], str
        ],
        *,
        application_id: UUID,
        manifest_id: UUID,
        queue: str,
        node_key: str,
        lifetime_seconds: int,
    ) -> None:
        if lifetime_seconds < 1:
            raise ValueError("模型验证运行期限必须为正数")
        self.registry = registry
        self.runs = runs
        self.guard = guard
        self.authority_writer = authority_writer
        self.scope_guard = scope_guard
        self.application_id = application_id
        self.manifest_id = manifest_id
        self.queue = queue
        self.node_key = node_key
        self.lifetime_seconds = lifetime_seconds

    def __call__(
        self,
        context: TrustedExecutionContext,
        authentication: ExportAuthentication,
        request: ModelVerificationInput,
        expected_version: str,
        key: str,
    ) -> ModelView:
        if context.action != "model.verify":
            raise PermissionError("模型验证操作与授权不一致")
        if authentication.authenticated_identity.principal_id != context.initiator_id:
            raise PermissionError("模型验证原身份与发起主体不一致")
        with self.registry.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            self.guard.authorize(connection, context, context.resource_id, "model.verify")
            scope_version = self.scope_guard(connection, context, authentication, request.scope_ref)
            model = self.registry.current(
                connection, context.environment_id, context.organization_id, context.resource_id
            )
            assets = read_verification_assets(
                connection,
                self.guard.assets,
                lambda current, revision: self.guard.asset_authority(current, context, revision),
                context,
                model,
                request,
            )
            if not any(item.required for item in assets.profile.required_checks) or any(
                item.check_id not in VERIFICATION_CHECKS for item in assets.profile.required_checks
            ):
                raise ModelInputError("模型验证配置包含尚未实现的检查项目")
            policy_context = self.guard.policy_authority(connection, context)
            if (
                policy_context.environment_id != context.environment_id
                or policy_context.organization_id != context.organization_id
                or policy_context.initiator_id != context.initiator_id
                or policy_context.executor_id != context.executor_id
                or policy_context.purpose != context.purpose
            ):
                raise PermissionError("政策读取授权与模型验证主体不一致")
            self.guard.policies.read_current_policy_in_transaction(
                connection,
                policy_context,
                assets.input.data_policy_ref,
                model.definition.provider,
                model.definition.region,
                self.guard.authorize,
            )
            verification_id, fresh = self.registry.begin_command(
                connection,
                context,
                "model.verify",
                key,
                {
                    "model_id": str(context.resource_id),
                    "expected_version": expected_version,
                    "input": request.model_dump(mode="json"),
                },
                uuid4(),
            )
            if not fresh:
                return model
            if model.version != expected_version:
                raise ModelVersionConflict("模型版本已经变化，请重新读取")
            if model.status != ModelStatus.Draft or model.revision != request.revision:
                raise ModelInputError("模型验证需要当前草稿的确切配置版本")
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection,
                context,
                CreateRunRequest(
                    application_id=self.application_id,
                    manifest_id=self.manifest_id,
                    input=RunInput3(
                        text="",
                        resource_ids=[],
                        variables={
                            "verification_id": str(verification_id),
                            "model_id": str(model.model_id),
                            "verification_input": request.model_dump(mode="json"),
                        },
                    ),
                    purpose=context.purpose,
                    deadline_at=datetime.now(UTC) + timedelta(seconds=self.lifetime_seconds),
                ),
                f"model-verify:{verification_id}",
                self.queue,
                self.node_key,
            )
            step_id = connection.execute(
                text(
                    "SELECT step_id FROM runtime.job WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run AND job_id=:job"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": run.run_id,
                    "job": job_id,
                },
            ).scalar_one()
            self.authority_writer(
                connection,
                context,
                authentication,
                request,
                verification_id,
                run.run_id,
                step_id,
                job_id,
                scope_version,
            )
            result = CapabilityVerificationResult.model_validate(
                {
                    "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "verification_id": verification_id,
                    "resource_kind": "MODEL",
                    "resource_id": model.model_id,
                    "revision": model.revision,
                    "profile_ref": request.profile_ref,
                    "run_id": run.run_id,
                    "call_ids": [],
                    "status": "Pending",
                    "checks": [
                        {
                            "check_id": item.check_id,
                            "required": item.required,
                            "status": "Pending",
                            "checked_at": None,
                            "evidence_refs": [],
                            "reason_ref": None,
                            "error": None,
                        }
                        for item in assets.profile.required_checks
                    ],
                    "result_ref": None,
                    "error": None,
                }
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.verification(environment_id,organization_id,"
                    "verification_id,model_id,revision,run_id,document,required_checks) "
                    "VALUES(:environment,:organization,:verification,:model,:revision,:run,"
                    ":document,:checks)"
                ).bindparams(
                    bindparam("document", type_=JSONB), bindparam("checks", type_=ARRAY(Text))
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "verification": verification_id,
                    "model": model.model_id,
                    "revision": int(model.revision),
                    "run": run.run_id,
                    "document": result.model_dump(mode="json"),
                    "checks": sorted(
                        item.check_id for item in assets.profile.required_checks if item.required
                    ),
                },
            )
            updated = ModelView.model_validate(
                {
                    **model.model_dump(),
                    "version": str(int(model.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "verification_state": VerificationState.Pending,
                    "verification_ref": verification_id,
                    "verification_revision": model.revision,
                }
            )
            self.registry.save_version(connection, updated, model.version)
            self.registry.record_verification_started(connection, context, updated, verification_id)
            return updated
