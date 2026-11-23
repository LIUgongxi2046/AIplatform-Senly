from collections.abc import Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.capability_models import CapabilityVerificationResult, ModelView
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.registry import ModelRegistry


class VerificationCancellationReconciler:
    def __init__(
        self,
        engine: Engine,
        registry: ModelRegistry,
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
    ) -> None:
        if registry.audit is None:
            raise ValueError("模型验证取消收敛需要审计服务")
        self.engine = engine
        self.registry = registry
        self.authorize = authorize

    def reconcile(
        self, context: TrustedExecutionContext, run_id: UUID, verification_id: UUID
    ) -> CapabilityVerificationResult:
        if context.action != "model.verification.reconcile":
            raise PermissionError("模型验证取消收敛需要独立授权")
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            self.authorize(connection, context, context.resource_id, "model.verification.reconcile")
            if context.initiator_id != context.executor_id:
                raise PermissionError("取消事实收敛需要独立服务身份")
            model_id = connection.execute(
                text(
                    "SELECT model_id FROM model_gateway.verification_authority "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND run_id=:run AND verification_id=:verification"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": run_id,
                    "verification": verification_id,
                },
            ).scalar_one()
            if model_id != context.resource_id:
                raise PermissionError("取消事实与当前授权模型不一致")
            row = connection.execute(
                text(
                    "SELECT result_document,model_document FROM "
                    "model_gateway.reconcile_cancelled_verification("
                    ":environment,:organization,:run,:verification,:executor)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": run_id,
                    "verification": verification_id,
                    "executor": context.executor_id,
                },
            ).one()
            result = CapabilityVerificationResult.model_validate(row.result_document)
            if row.model_document is not None:
                model = ModelView.model_validate(row.model_document)
                self.registry.record_verification_cancelled(connection, context, model, run_id)
            return result
