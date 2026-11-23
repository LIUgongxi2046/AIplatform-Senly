from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.capability_models import (
    ModelVerificationReviewedEvent,
    ModelVerificationReviewInput,
    ModelVerificationReviewView,
    ModelView,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import ModelInputError, ModelVersionConflict
from senly.model_gateway.registry import ModelRegistry

CAPABILITIES_SCHEMA = "urn:senly:lld:capabilities:1.0.0#/$defs/"


class ModelVerificationReviewService:
    def __init__(
        self,
        engine: Engine,
        registry: ModelRegistry,
        schemas: SchemaRegistry,
        authorize: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
    ) -> None:
        if registry.audit is None:
            raise ValueError("模型验证人工复核需要审计服务")
        self.engine = engine
        self.registry = registry
        self.schemas = schemas
        self.authorize = authorize

    def submit(
        self,
        context: TrustedExecutionContext,
        verification_id: UUID,
        request: ModelVerificationReviewInput,
        key: str,
    ) -> ModelVerificationReviewView:
        if context.action != "model.verification.review":
            raise PermissionError("模型验证复核需要独立授权")
        if request.verification_id != verification_id:
            raise ModelInputError("复核请求与原验证记录不一致")
        self.schemas.validate_reference(
            CAPABILITIES_SCHEMA + "ModelVerificationReviewInput", request.model_dump(mode="json")
        )
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            self.authorize(connection, context, context.resource_id, "model.verification.review")
            kind = connection.execute(
                text(
                    "SELECT kind FROM identity.principal "
                    "WHERE environment_id=:environment AND principal_id=:principal"
                ),
                {"environment": context.environment_id, "principal": context.executor_id},
            ).scalar_one()
            if kind != "EMPLOYEE" or context.initiator_id != context.executor_id:
                raise PermissionError("模型验证人工复核需要当前员工身份")
            model = self.registry.current(
                connection, context.environment_id, context.organization_id, context.resource_id
            )
            payload: dict[str, JsonValue] = {
                "model_id": str(context.resource_id),
                "input": request.model_dump(mode="json"),
            }
            review_id, fresh = self.registry.begin_command(
                connection, context, "model.verification.review", key, payload, uuid4()
            )
            if not fresh:
                return self._read(connection, context, verification_id, review_id)
            if model.version != request.expected_version:
                raise ModelVersionConflict("模型版本已经变化，请重新读取")
            original = connection.execute(
                text(
                    "SELECT v.revision,v.run_id,original.initiator_id "
                    "FROM model_gateway.verification v JOIN runtime.run original "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                    "AND v.model_id=:model AND v.verification_id=:verification FOR SHARE OF v"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "model": context.resource_id,
                    "verification": verification_id,
                },
            ).one_or_none()
            if original is None:
                raise LookupError("当前模型没有对应验证记录")
            if original.initiator_id == context.executor_id:
                raise PermissionError("模型验证发起人不能复核本人发起的验证")
            now = datetime.now(UTC)
            view = ModelVerificationReviewView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                review_id=review_id,
                model_id=model.model_id,
                revision=str(original.revision),
                run_id=original.run_id,
                verification_id=verification_id,
                decision=request.decision,
                reason=request.reason,
                confirmed=request.confirmed,
                actor_id=context.executor_id,
                created_at=now,
                version=str(int(model.version) + 1),
            )
            self.schemas.validate_reference(
                CAPABILITIES_SCHEMA + "ModelVerificationReviewView", view.model_dump(mode="json")
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.verification_review "
                    "(environment_id,organization_id,review_id,model_id,verification_id,revision,"
                    "run_id,decision,reason,confirmed,actor_id,created_at,model_version,"
                    "request_hash) "
                    "VALUES (:environment,:organization,:review,:model,:verification,:revision,"
                    ":run,:decision,:reason,:confirmed,:actor,:created,:version,:request_hash)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "review": review_id,
                    "model": model.model_id,
                    "verification": verification_id,
                    "revision": int(view.revision),
                    "run": view.run_id,
                    "decision": view.decision.value,
                    "reason": view.reason,
                    "confirmed": view.confirmed,
                    "actor": view.actor_id,
                    "created": now,
                    "version": int(view.version),
                    "request_hash": parameter_digest(payload),
                },
            )
            updated = ModelView.model_validate(
                {**model.model_dump(), "version": view.version, "updated_at": now}
            )
            self.registry.save_version(connection, updated, model.version)
            self.registry.record_verification_reviewed(connection, context, updated, view)
            event = ModelVerificationReviewedEvent(
                event_id=uuid4(),
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                aggregate_id=model.model_id,
                aggregate_version=view.version,
                event_type="model.verification.reviewed",
                schema_version="1.0.0",
                payload_ref=review_id,
            )
            self.schemas.validate_reference(
                CAPABILITIES_SCHEMA + "ModelVerificationReviewedEvent",
                event.model_dump(mode="json"),
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.outbox(event_id,environment_id,organization_id,"
                    "aggregate_id,aggregate_version,event_type,schema_version,payload_ref) "
                    "VALUES(:event_id,:environment_id,:organization_id,:aggregate_id,"
                    ":aggregate_version,:event_type,:schema_version,:payload_ref)"
                ),
                {**event.model_dump(), "aggregate_version": int(event.aggregate_version)},
            )
            return view

    def _read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        verification_id: UUID,
        review_id: UUID | None,
    ) -> ModelVerificationReviewView:
        review_filter = " AND r.review_id=:review" if review_id is not None else ""
        row = connection.execute(
            text(
                "SELECT r.environment_id,r.organization_id,r.review_id,r.model_id,r.revision,"
                "r.run_id,r.verification_id,r.decision,r.reason,r.confirmed,r.actor_id,"
                "r.created_at,r.model_version FROM model_gateway.verification_review r "
                "JOIN model_gateway.verification v USING "
                "(environment_id,organization_id,model_id,revision,verification_id,run_id) "
                "JOIN runtime.run original USING(environment_id,organization_id,run_id) "
                "WHERE r.environment_id=:environment AND r.organization_id=:organization "
                "AND r.model_id=:model AND r.verification_id=:verification"
                + review_filter
                + " ORDER BY r.model_version DESC LIMIT 1"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "model": context.resource_id,
                "verification": verification_id,
                "review": review_id,
            },
        ).mappings().one_or_none()
        if row is None:
            raise LookupError("当前验证没有对应人工复核记录")
        value = dict(row)
        value["revision"] = str(value["revision"])
        value["version"] = str(value.pop("model_version"))
        view = ModelVerificationReviewView.model_validate(value)
        view = view.model_copy(update={"created_at": view.created_at.astimezone(UTC)})
        self.schemas.validate_reference(
            CAPABILITIES_SCHEMA + "ModelVerificationReviewView", view.model_dump(mode="json")
        )
        return view

    def read(
        self,
        context: TrustedExecutionContext,
        verification_id: UUID,
        review_id: UUID | None = None,
    ) -> ModelVerificationReviewView:
        with self.engine.begin() as connection:
            self.registry.set_scope(connection, context.environment_id, context.organization_id)
            self.authorize(connection, context, context.resource_id, "model.read")
            return self._read(connection, context, verification_id, review_id)
