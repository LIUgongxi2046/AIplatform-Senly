from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, JsonValue
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import bindparam, text

from senly.contracts.data_models import (
    ActionDefinition,
    DataErrorModel,
    DataQualityState,
    DataResourceStatus,
    DataValidateInput,
    DataValidationResult,
    DataValidationState,
    RecoveryAction,
)
from senly.contracts.data_models import RuleView as DataRuleView
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.ontology import store
from senly.ontology.action_dependencies import current_action_dependencies
from senly.ontology.governance_store import mark_dependency_revalidation
from senly.ontology.models import (
    KIND_LABELS,
    RELATION_LABELS,
    RULE_KIND_LABELS,
    STATUS_LABELS,
    VALIDATION_LABELS,
    ActionRuleInput,
    ConsumerPage,
    ConsumerView,
    DisableInput,
    ImpactView,
    ObjectCreateInput,
    ObjectKind,
    ObjectPage,
    ObjectStatus,
    ObjectView,
    OntologyFailureCode,
    PublishInput,
    RelationPage,
    RelationStatus,
    RelationView,
    RuleCreateInput,
    RuleKind,
    RulePage,
    RulePatchInput,
    RuleView,
    ValidateInput,
    ValidationState,
)
from senly.ontology.rule_validation import RuleValidationScheduler

PrincipalName = object


class OntologyFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class OntologyService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: Any | None = None,
        validation: RuleValidationScheduler | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.validation = validation

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise OntologyFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise OntologyFailure(
                403, OntologyFailureCode.DENIED.value, "当前请求超出授权动作"
            )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: str,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
        outcome: Outcome = Outcome.Succeeded,
        run_id: UUID | None = None,
        step_id: UUID | None = None,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=UUID(resource_id),
                event_type=event_type,
                run_id=run_id,
                step_id=step_id,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise OntologyFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def audit_validation_failure(
        self, connection: Connection, context: TrustedExecutionContext, rule_id: UUID,
        revision: int, run_id: UUID, step_id: UUID, result_ref: UUID,
    ) -> None:
        self._audit(
            connection, context, resource_id=str(rule_id), event_type="business_rule.verified",
            object_ref=f"ontology.business_rule/{rule_id}", object_version=revision,
            evidence=[str(result_ref)], outcome=Outcome.Failed, run_id=run_id, step_id=step_id,
        )

    def audit_validation_expiry(
        self, connection: Connection, context: TrustedExecutionContext, rule_id: UUID,
        revision: int, run_id: UUID, step_id: UUID,
    ) -> None:
        self._audit(
            connection, context, resource_id=str(rule_id),
            event_type="business_rule.verify.expired",
            object_ref=f"ontology.business_rule/{rule_id}", object_version=revision,
            evidence=[str(run_id), str(step_id)], outcome=Outcome.Failed,
            run_id=run_id, step_id=step_id,
        )

    def _serialize_write(
        self, connection: Connection, scope: dict[str, str], operation: str, key: str
    ) -> None:
        lock_key = f"{operation}:{scope['environment']}:{scope['organization']}:{key}"
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock_key}
        )

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
        request_basis: dict[str, Any] | None = None,
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                command_id=str(store.new_id()),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                request_basis=request_basis,
                created_at=datetime.now(UTC),
            )
        )

    @staticmethod
    def _time(value: Any) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError("时间字段类型无效")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        raise OntologyFailure(422, "PRINCIPAL_NAME_UNAVAILABLE", "当前范围无法确认人员姓名")

    @staticmethod
    def _definition(body: BaseModel) -> dict[str, Any]:
        return body.model_dump(mode="json")

    # 业务对象

    def _object_view(self, row: RowMapping) -> ObjectView:
        status = ObjectStatus(str(row["status"]))
        kind = ObjectKind(str(row["kind"]))
        validation = ValidationState(str(row["validation_state"]))
        return ObjectView(
            object_id=str(row["object_id"]),
            version=str(row["version"]),
            name=str(row["name"]),
            kind=kind.value,
            kind_label=KIND_LABELS[kind],
            identifier=str(row["identifier"]),
            fields_text=str(row["fields_text"]),
            relation_endpoint=str(row["relation_endpoint"]),
            cardinality=str(row["cardinality"]),
            valid_from=self._time(row["valid_from"]),
            valid_until=None if row["valid_until"] is None else self._time(row["valid_until"]),
            source_mapping=str(row["source_mapping"]),
            permission=str(row["permission"]),
            status=status.value,
            status_label=STATUS_LABELS[status],
            validation_state=validation.value,
            validation_label=VALIDATION_LABELS[validation],
            owner_id=str(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
        )

    def _object_row(
        self, connection: Connection, scope: dict[str, str], object_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.object_definition).where(
            store.object_definition.c.environment_id == scope["environment"],
            store.object_definition.c.organization_id == scope["organization"],
            store.object_definition.c.object_id == object_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OntologyFailure(
                404, OntologyFailureCode.UNAVAILABLE.value, "当前范围没有对应业务对象"
            )
        return row

    def list_objects(
        self,
        context: TrustedExecutionContext,
        *,
        status: ObjectStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> ObjectPage:
        self._require_action(context, "business_object.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.object_definition).where(
                store.object_definition.c.environment_id == scope["environment"],
                store.object_definition.c.organization_id == scope["organization"],
            )
            if status is not None:
                statement = statement.where(
                    store.object_definition.c.status == status.value
                )
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    store.object_definition.c.name.like(pattern)
                    | store.object_definition.c.identifier.like(pattern)
                )
            statement = statement.order_by(store.object_definition.c.name).limit(limit + 1)
            rows = connection.execute(statement).mappings().all()
            items = [self._object_view(row) for row in rows[:limit]]
            next_cursor = None
            if len(rows) > limit:
                next_cursor = items[-1].object_id
            return ObjectPage(items=items, next_cursor=next_cursor)

    def get_object(self, context: TrustedExecutionContext, object_id: str) -> ObjectView:
        self._require_action(context, "business_object.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            return self._object_view(self._object_row(connection, scope, object_id, lock=False))

    def create_object(
        self, context: TrustedExecutionContext, body: ObjectCreateInput, key: str
    ) -> ObjectView:
        self._require_action(context, "business_object.create")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            if body.valid_until is not None and body.valid_until <= body.valid_from:
                raise OntologyFailure(
                    422, OntologyFailureCode.INVALID.value, "生效区间无效"
                )
            existing = (
                connection.execute(
                    select(store.object_definition).where(
                        store.object_definition.c.environment_id == scope["environment"],
                        store.object_definition.c.organization_id == scope["organization"],
                        store.object_definition.c.identifier == body.identifier,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                raise OntologyFailure(
                    409, "OBJECT_IDENTIFIER_CONFLICT", "对象标识已经存在"
                )
            object_id = str(store.new_id())
            definition = self._definition(body)
            connection.execute(
                store.object_definition.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    object_id=object_id,
                    version=1,
                    name=body.name,
                    kind=body.kind.value,
                    identifier=body.identifier,
                    fields_text=body.fields_text,
                    relation_endpoint=body.relation_endpoint,
                    cardinality=body.cardinality,
                    valid_from=body.valid_from,
                    valid_until=body.valid_until,
                    source_mapping=body.source_mapping,
                    permission=body.permission,
                    status=ObjectStatus.DRAFT.value,
                    owner_id=str(context.executor_id),
                    owner_name=self._name_for(context.executor_id, body.name),
                    definition=definition,
                    validation_state=ValidationState.NOT_RUN.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=object_id,
                event_type="business_object.create",
                object_ref=f"ontology.business_object/{object_id}",
                object_version=1,
                evidence=[key],
            )
            row = self._object_row(connection, scope, object_id, lock=True)
            return self._object_view(row)

    def patch_object(
        self,
        context: TrustedExecutionContext,
        object_id: str,
        body: ObjectCreateInput,
        expected_version: str,
    ) -> ObjectView:
        self._require_action(context, "business_object.update_draft")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._object_row(connection, scope, object_id, lock=True)
            if str(row["version"]) != expected_version:
                raise OntologyFailure(
                    409, OntologyFailureCode.CONFLICT.value, "对象版本已经变化"
                )
            if row["status"] not in (ObjectStatus.DRAFT.value, ObjectStatus.FAILED.value):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "只有草稿或失败对象可以修改"
                )
            if body.valid_until is not None and body.valid_until <= body.valid_from:
                raise OntologyFailure(
                    422, OntologyFailureCode.INVALID.value, "生效区间无效"
                )
            version = int(row["version"]) + 1
            connection.execute(
                store.object_definition.update()
                .where(
                    store.object_definition.c.environment_id == scope["environment"],
                    store.object_definition.c.organization_id == scope["organization"],
                    store.object_definition.c.object_id == object_id,
                )
                .values(
                    version=version,
                    name=body.name,
                    kind=body.kind.value,
                    identifier=body.identifier,
                    fields_text=body.fields_text,
                    relation_endpoint=body.relation_endpoint,
                    cardinality=body.cardinality,
                    valid_from=body.valid_from,
                    valid_until=body.valid_until,
                    source_mapping=body.source_mapping,
                    permission=body.permission,
                    definition=self._definition(body),
                    validation_state=ValidationState.NOT_RUN.value,
                    status=ObjectStatus.DRAFT.value,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=object_id,
                event_type="business_object.update",
                object_ref=f"ontology.business_object/{object_id}",
                object_version=version,
                evidence=[expected_version],
            )
            return self._object_view(self._object_row(connection, scope, object_id, lock=True))

    def _validate_fields(self, body: ObjectCreateInput) -> None:
        if body.valid_until is not None and body.valid_until <= body.valid_from:
            raise OntologyFailure(422, OntologyFailureCode.INVALID.value, "生效区间无效")
        if body.kind == ObjectKind.RELATION_TYPE and not body.relation_endpoint.strip():
            raise OntologyFailure(422, OntologyFailureCode.INVALID.value, "关系端点缺失")

    def validate_object(
        self, context: TrustedExecutionContext, object_id: str, body: ValidateInput, key: str
    ) -> ObjectView:
        self._require_action(context, "business_object.validate")
        digest = parameter_digest({"object_id": object_id, "reason": body.reason, "key": key})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(
                connection, context, "business_object.validate", key, digest
            )
            if replayed is not None:
                return ObjectView.model_validate(replayed)
            row = self._object_row(connection, scope, object_id, lock=True)
            if row["status"] not in (
                ObjectStatus.DRAFT.value,
                ObjectStatus.VALIDATING.value,
                ObjectStatus.FAILED.value,
            ):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前状态不能验证"
                )
            version = int(row["version"])
            try:
                self._validate_fields(
                    ObjectCreateInput(
                        name=str(row["name"]),
                        kind=ObjectKind(str(row["kind"])),
                        identifier=str(row["identifier"]),
                        fields_text=str(row["fields_text"]),
                        relation_endpoint=str(row["relation_endpoint"]),
                        cardinality=str(row["cardinality"]),
                        valid_from=self._time(row["valid_from"]),
                        valid_until=(
                            None if row["valid_until"] is None else self._time(row["valid_until"])
                        ),
                        source_mapping=str(row["source_mapping"]),
                        permission=str(row["permission"]),
                    )
                )
                status = ObjectStatus.READY.value
                validation_state = ValidationState.PASSED.value
            except OntologyFailure:
                status = ObjectStatus.FAILED.value
                validation_state = ValidationState.FAILED.value
            connection.execute(
                store.object_definition.update()
                .where(
                    store.object_definition.c.environment_id == scope["environment"],
                    store.object_definition.c.organization_id == scope["organization"],
                    store.object_definition.c.object_id == object_id,
                )
                .values(status=status, validation_state=validation_state, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=object_id,
                event_type="business_object.validate",
                object_ref=f"ontology.business_object/{object_id}",
                object_version=version,
                evidence=[key],
                outcome=(
                    Outcome.Succeeded
                    if validation_state == ValidationState.PASSED.value
                    else Outcome.Failed
                ),
            )
            view = self._object_view(self._object_row(connection, scope, object_id, lock=True))
            self._remember(
                connection,
                context,
                operation="business_object.validate",
                key=key,
                digest=digest,
                resource_id=object_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def publish_object(
        self, context: TrustedExecutionContext, object_id: str, body: PublishInput, key: str
    ) -> ObjectView:
        self._require_action(context, "business_object.publish")
        digest = parameter_digest(
            {"object_id": object_id, "reason": body.reason, "key": key}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(
                connection, context, "business_object.publish", key, digest
            )
            if replayed is not None:
                return ObjectView.model_validate(replayed)
            row = self._object_row(connection, scope, object_id, lock=True)
            if row["status"] != ObjectStatus.READY.value:
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "对象未通过验证，不能发布"
                )
            if row["validation_state"] != ValidationState.PASSED.value:
                raise OntologyFailure(
                    409, OntologyFailureCode.DEPENDENCY.value, "对象验证未通过，不能发布"
                )
            version = int(row["version"])
            connection.execute(
                store.object_definition.update()
                .where(
                    store.object_definition.c.environment_id == scope["environment"],
                    store.object_definition.c.organization_id == scope["organization"],
                    store.object_definition.c.object_id == object_id,
                )
                .values(status=ObjectStatus.PUBLISHED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=object_id,
                event_type="business_object.publish",
                object_ref=f"ontology.business_object/{object_id}",
                object_version=version,
                evidence=[key, body.impact_snapshot, body.review],
            )
            view = self._object_view(self._object_row(connection, scope, object_id, lock=True))
            self._remember(
                connection,
                context,
                operation="business_object.publish",
                key=key,
                digest=digest,
                resource_id=object_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def disable_object(
        self, context: TrustedExecutionContext, object_id: str, body: DisableInput, key: str
    ) -> ObjectView:
        self._require_action(context, "business_object.disable")
        digest = parameter_digest(
            {"object_id": object_id, "reason": body.reason, "key": key}
        )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replayed = self._replay(
                connection, context, "business_object.disable", key, digest
            )
            if replayed is not None:
                return ObjectView.model_validate(replayed)
            row = self._object_row(connection, scope, object_id, lock=True)
            if row["status"] not in (
                ObjectStatus.READY.value,
                ObjectStatus.PUBLISHED.value,
            ):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前状态不能停用"
                )
            version = int(row["version"])
            connection.execute(
                store.object_definition.update()
                .where(
                    store.object_definition.c.environment_id == scope["environment"],
                    store.object_definition.c.organization_id == scope["organization"],
                    store.object_definition.c.object_id == object_id,
                )
                .values(status=ObjectStatus.DISABLED.value, updated_at=now)
            )
            self._audit(
                connection,
                context,
                resource_id=object_id,
                event_type="business_object.disable",
                object_ref=f"ontology.business_object/{object_id}",
                object_version=version,
                evidence=[key, body.impact_snapshot, body.handling_plan],
            )
            view = self._object_view(self._object_row(connection, scope, object_id, lock=True))
            self._remember(
                connection,
                context,
                operation="business_object.disable",
                key=key,
                digest=digest,
                resource_id=object_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    # 业务规则

    def _rule_view(self, row: RowMapping) -> RuleView:
        status = ObjectStatus(str(row["status"]))
        kind = RuleKind(str(row["kind"]))
        validation = ValidationState(str(row["validation_state"]))
        payload = row["definition"]
        action = ActionDefinition.model_validate(payload) if "tool_binding" in payload else None
        return RuleView(
            rule_id=str(row["rule_id"]),
            version=str(row["version"]),
            name=str(row["name"]),
            kind=kind.value,
            kind_label=RULE_KIND_LABELS[kind],
            inputs_text=str(row["inputs_text"]),
            outputs_text=str(row["outputs_text"]),
            unit=str(row["unit"]),
            subject=str(row["subject"]),
            approval=str(row["approval"]),
            tool=str(row["tool"]),
            unique_key=str(row["unique_key"]),
            completion_state=str(row["completion_state"]),
            description=str(row["description"]),
            status=status.value,
            status_label=STATUS_LABELS[status],
            validation_state=validation.value,
            validation_label=VALIDATION_LABELS[validation],
            owner_id=str(row["owner_id"]),
            owner_name=str(row["owner_name"]),
            created_at=self._time(row["created_at"]),
            updated_at=self._time(row["updated_at"]),
            definition=action,
        )

    def _rule_row(
        self, connection: Connection, scope: dict[str, str], rule_id: str, *, lock: bool
    ) -> RowMapping:
        statement = select(store.rule_definition).where(
            store.rule_definition.c.environment_id == scope["environment"],
            store.rule_definition.c.organization_id == scope["organization"],
            store.rule_definition.c.rule_id == rule_id,
        )
        if lock:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise OntologyFailure(
                404, OntologyFailureCode.UNAVAILABLE.value, "当前范围没有对应业务规则"
            )
        return row

    def list_rules(
        self,
        context: TrustedExecutionContext,
        *,
        status: ObjectStatus | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> RulePage:
        self._require_action(context, "business_rule.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            statement = select(store.rule_definition).where(
                store.rule_definition.c.environment_id == scope["environment"],
                store.rule_definition.c.organization_id == scope["organization"],
            )
            if status is not None:
                statement = statement.where(store.rule_definition.c.status == status.value)
            if query:
                statement = statement.where(
                    store.rule_definition.c.name.like(f"%{query}%")
                )
            statement = statement.order_by(store.rule_definition.c.name).limit(limit + 1)
            rows = connection.execute(statement).mappings().all()
            items = [self._rule_view(row) for row in rows[:limit]]
            next_cursor = items[-1].rule_id if len(rows) > limit else None
            return RulePage(items=items, next_cursor=next_cursor)

    def get_rule(
        self, context: TrustedExecutionContext, rule_id: str, *, revision: str | None = None
    ) -> RuleView:
        self._require_action(context, "business_rule.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            if revision is None:
                return self._rule_view(self._rule_row(connection, scope, rule_id, lock=False))
            snapshot = connection.execute(
                select(store.command.c.response).where(
                    store.command.c.environment_id == scope["environment"],
                    store.command.c.organization_id == scope["organization"],
                    store.command.c.operation == "business_rule.publish",
                    store.command.c.resource_id == rule_id,
                    store.command.c.result_version == int(revision),
                )
            ).scalar_one_or_none()
            if snapshot is None:
                raise OntologyFailure(
                    404, OntologyFailureCode.UNAVAILABLE.value, "当前范围没有该规则的发布修订"
                )
            return RuleView.model_validate(snapshot)

    def create_rule(
        self, context: TrustedExecutionContext, body: RuleCreateInput | ActionRuleInput, key: str
    ) -> RuleView:
        operation = "business_rule.create"
        self._require_action(context, operation)
        digest = parameter_digest({
            "executor_id": str(context.executor_id),
            "initiator_id": str(context.initiator_id),
            "purpose": context.purpose,
            "input": body.model_dump(mode="json"),
        })
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._serialize_write(connection, scope, operation, key)
            replay = self._replay(connection, context, operation, key, digest)
            if replay is not None:
                row = self._rule_row(connection, scope, replay["rule_id"], lock=False)
                return self._rule_view(row)
            values = self._rule_values(connection, scope, body, context.executor_id)
            self._require_available_rule_name(connection, scope, values["name"])
            rule_id = str(store.new_id())
            connection.execute(
                store.rule_definition.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    rule_id=rule_id,
                    version=1,
                    **values,
                    status=ObjectStatus.DRAFT.value,
                    owner_id=str(context.executor_id),
                    owner_name=self._name_for(context.executor_id, str(context.executor_id)),
                    validation_state=ValidationState.NOT_RUN.value,
                    created_at=now,
                    updated_at=now,
                    created_by=str(context.executor_id),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=rule_id,
                event_type=operation,
                object_ref=f"ontology.business_rule/{rule_id}",
                object_version=1,
                evidence=[key],
            )
            view = self._rule_view(self._rule_row(connection, scope, rule_id, lock=True))
            self._remember(
                connection, context, operation=operation, key=key, digest=digest,
                resource_id=rule_id, version=1, response={"rule_id": rule_id},
            )
            return view

    def _rule_values(
        self,
        connection: Connection,
        scope: dict[str, str],
        body: RuleCreateInput | ActionRuleInput,
        owner_id: UUID,
    ) -> dict[str, Any]:
        if isinstance(body, RuleCreateInput):
            definition = self._definition(body)
            return {**definition, "definition": definition}
        action = body.definition
        if action.owner_id != owner_id:
            raise OntologyFailure(403, OntologyFailureCode.DENIED.value, "动作负责人不符合当前授权")
        if not current_action_dependencies(connection, scope, action):
            raise OntologyFailure(
                409, OntologyFailureCode.DEPENDENCY.value, "动作的来源或工具修订当前不可用"
            )
        return {
            "name": action.name,
            "kind": action.kind,
            "inputs_text": action.parameter_schema_ref,
            "outputs_text": action.completion_evidence_schema_ref,
            "unit": "",
            "subject": str(action.scope_ref),
            "approval": str(action.approval_policy_ref),
            "tool": str(action.tool_binding.resource_id),
            "unique_key": "",
            "completion_state": action.completion_evidence_schema_ref,
            "description": action.description,
            "definition": action.model_dump(mode="json"),
        }

    def _require_available_rule_name(
        self, connection: Connection, scope: dict[str, str], name: str
    ) -> None:
        self._serialize_write(connection, scope, "business_rule.name", name)
        existing = connection.scalar(
            select(store.rule_definition.c.rule_id).where(
                store.rule_definition.c.environment_id == scope["environment"],
                store.rule_definition.c.organization_id == scope["organization"],
                store.rule_definition.c.name == name,
            ).limit(1)
        )
        if existing is not None:
            raise OntologyFailure(409, "RULE_NAME_CONFLICT", "规则名称已经存在")

    def patch_rule(
        self,
        context: TrustedExecutionContext,
        rule_id: str,
        body: RulePatchInput | ActionRuleInput,
        expected_version: str,
    ) -> RuleView:
        operation = "business_rule.update_draft"
        self._require_action(context, operation)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._rule_row(connection, scope, rule_id, lock=True)
            if str(row["version"]) != expected_version:
                raise OntologyFailure(
                    409, OntologyFailureCode.CONFLICT.value, "规则版本已经变化"
                )
            kind = body.definition.kind if isinstance(body, ActionRuleInput) else body.kind.value
            if row["kind"] != kind:
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "规则类型已经固定"
                )
            if row["status"] not in (
                ObjectStatus.DRAFT.value,
                ObjectStatus.FAILED.value,
                ObjectStatus.READY.value,
                ObjectStatus.PUBLISHED.value,
            ):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前状态不能更新规则草稿"
                )
            if "tool_binding" in row["definition"] and not isinstance(body, ActionRuleInput):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前动作草稿需要结构化定义"
                )
            values = self._rule_values(connection, scope, body, UUID(row["owner_id"]))
            if row["name"] != values["name"]:
                self._require_available_rule_name(connection, scope, values["name"])
            version = int(row["version"]) + 1
            connection.execute(
                store.rule_definition.update()
                .where(
                    store.rule_definition.c.environment_id == scope["environment"],
                    store.rule_definition.c.organization_id == scope["organization"],
                    store.rule_definition.c.rule_id == rule_id,
                )
                .values(
                    **values,
                    version=version,
                    status=ObjectStatus.DRAFT.value,
                    validation_state=ValidationState.NOT_RUN.value,
                    updated_at=datetime.now(UTC),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=rule_id,
                event_type=operation,
                object_ref=f"ontology.business_rule/{rule_id}",
                object_version=version,
                evidence=[],
            )
            return self._rule_view(self._rule_row(connection, scope, rule_id, lock=True))

    def schedule_rule_validation(
        self,
        context: TrustedExecutionContext,
        rule_id: UUID,
        body: DataValidateInput,
        key: str,
        expected_version: str | None,
    ) -> DataRuleView:
        operation = "business_rule.validate"
        self._require_action(context, operation)
        if context.resource_id != rule_id:
            raise OntologyFailure(403, OntologyFailureCode.DENIED.value, "验证授权不属于当前规则")
        if expected_version is None:
            raise OntologyFailure(428, "VERSION_REQUIRED", "验证规则需要当前版本")
        if self.validation is None:
            raise OntologyFailure(503, "RULE_VALIDATOR_UNAVAILABLE", "规则验证任务入口未登记")
        digest = parameter_digest({
            "input": body.model_dump(mode="json"), "expected_version": expected_version,
            "rule_id": str(rule_id), "executor_id": str(context.executor_id),
            "initiator_id": str(context.initiator_id), "purpose": context.purpose,
        })
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._serialize_write(connection, scope, operation, key)
            current = self.validation.assets.authorize(connection, context, rule_id, operation)
            if current.model_copy(update={"checked_at": context.checked_at}) != context:
                raise OntologyFailure(
                    409, "RULE_VALIDATION_AUTHORITY_CHANGED", "当前验证授权已变化"
                )
            replay = self._replay(connection, context, operation, key, digest)
            if replay is not None:
                return DataRuleView.model_validate(replay)
            row = self._rule_row(connection, scope, str(rule_id), lock=True)
            revision = str(row["version"])
            if revision != expected_version or revision != body.revision:
                raise OntologyFailure(409, OntologyFailureCode.CONFLICT.value, "验证修订已变化")
            if row["status"] not in (ObjectStatus.DRAFT.value, ObjectStatus.FAILED.value):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前状态不能受理验证"
                )
            definition = row["definition"]
            if row["kind"] != RuleKind.ACTION.value or "tool_binding" not in definition:
                raise OntologyFailure(
                    409, OntologyFailureCode.DEPENDENCY.value, "规则未登记结构化验证输入"
                )
            operation_id = store.new_id()
            result, step_id, job_id = self.validation.schedule(
                connection, context, body, parameter_digest(definition), operation_id
            )
            connection.execute(text("""
                INSERT INTO ontology.rule_validation_request
                    (environment_id,organization_id,operation_id,rule_id,revision,
                     run_id,step_id,job_id,result)
                VALUES (:env,:org,:operation_id,:rule_id,:revision,:run,:step,:job,:result)
            """).bindparams(bindparam("result", type_=JSONB)), {
                "env": context.environment_id, "org": context.organization_id,
                "operation_id": operation_id, "rule_id": rule_id, "revision": int(revision),
                "run": result.run_id, "step": step_id, "job": job_id,
                "result": result.model_dump(mode="json"),
            })
            now = datetime.now(UTC)
            connection.execute(store.rule_definition.update().where(
                store.rule_definition.c.environment_id == scope["environment"],
                store.rule_definition.c.organization_id == scope["organization"],
                store.rule_definition.c.rule_id == str(rule_id),
            ).values(
                status=ObjectStatus.VALIDATING.value,
                validation_state=ValidationState.NOT_RUN.value,
                updated_at=now,
            ))
            reference = f"/api/v1/rules/{rule_id}/validations/{operation_id}"
            view = DataRuleView(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=rule_id, revision=revision, version=revision,
                status=DataResourceStatus.Validating, created_by=UUID(row["created_by"]),
                created_at=self._time(row["created_at"]), updated_at=now,
                validation_revision=None, validation_ref=None, active_publication=None,
                quality_state=DataQualityState.NOT_CHECKED, watermark=None, last_sync_ref=None,
                operation_result_ref=reference, lineage_ref=None, consumer_set_ref=None,
                restriction_ref=None, definition=ActionDefinition.model_validate(definition),
            )
            self._audit(
                connection, context, resource_id=str(rule_id), event_type=operation,
                object_ref=f"ontology.business_rule/{rule_id}", object_version=int(revision),
                evidence=[reference, str(result.run_id)], outcome=Outcome.Accepted,
            )
            self._remember(
                connection, context, operation=operation, key=key, digest=digest,
                resource_id=str(rule_id), version=int(revision),
                response=view.model_dump(mode="json"),
            )
            return view

    def read_rule_validation(
        self, context: TrustedExecutionContext, rule_id: UUID, operation_id: UUID
    ) -> DataValidationResult:
        self._require_action(context, "business_rule.read")
        if context.resource_id != rule_id:
            raise OntologyFailure(403, OntologyFailureCode.DENIED.value, "读取授权不属于当前规则")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            if self.validation is not None:
                current = self.validation.assets.authorize(
                    connection, context, rule_id, "business_rule.read"
                )
                if current.model_copy(update={"checked_at": context.checked_at}) != context:
                    raise OntologyFailure(
                        409, "RULE_VALIDATION_AUTHORITY_CHANGED", "当前读取授权已变化"
                    )
            record = connection.execute(text("""
                SELECT CASE WHEN v.operation_id IS NULL THEN q.result ELSE r.content END
                           AS document,
                       original.status AS execution_status
                FROM ontology.rule_validation_request q
                JOIN runtime.run original USING (environment_id,organization_id,run_id)
                LEFT JOIN ontology.rule_validation_result v
                  USING (environment_id,organization_id,operation_id,run_id,step_id)
                LEFT JOIN runtime.result r USING (environment_id,organization_id,run_id,result_ref)
                WHERE q.environment_id=:env AND q.organization_id=:org AND q.rule_id=:rule_id
                  AND q.operation_id=:operation_id
            """), {"env": context.environment_id, "org": context.organization_id,
                   "rule_id": rule_id, "operation_id": operation_id}).one_or_none()
            if record is None:
                raise OntologyFailure(404, OntologyFailureCode.UNAVAILABLE.value, "验证请求不存在")
            result = DataValidationResult.model_validate(record.document)
            if record.execution_status == "Expired" and result.state == DataValidationState.NOT_RUN:
                result.state = DataValidationState.Failed
                result.error = DataErrorModel(
                    code="RULE_VALIDATION_EXPIRED",
                    request_id=operation_id,
                    message="规则核验运行已经到期",
                    recovery_action=RecoveryAction.READ_CURRENT,
                    retryable=False,
                    related_refs=[],
                )
            return result

    def validate_rule(
        self,
        context: TrustedExecutionContext,
        rule_id: str,
        body: ValidateInput,
        key: str,
        *,
        expected_version: str | None = None,
    ) -> RuleView:
        operation = "business_rule.validate"
        self._require_action(context, operation)
        digest = parameter_digest({"rule_id": rule_id, "reason": body.reason, "key": key})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._serialize_write(connection, scope, operation, key)
            row = self._rule_row(connection, scope, rule_id, lock=True)
            version = int(row["version"])
            if expected_version is not None and str(version) != expected_version:
                raise OntologyFailure(
                    409, OntologyFailureCode.CONFLICT.value, "规则版本已经变化"
                )
            if row["kind"] == RuleKind.ACTION.value:
                raise OntologyFailure(
                    409, OntologyFailureCode.DEPENDENCY.value, "动作需要核验原审批及前置条件"
                )
            replayed = self._replay(connection, context, operation, key, digest)
            if replayed is not None:
                result = RuleView.model_validate(replayed)
                if result.version != str(version):
                    raise OntologyFailure(409, "IDEMPOTENCY_KEY_REUSED", "验证所用规则已经修订")
                return result
            if row["status"] not in (
                ObjectStatus.DRAFT.value,
                ObjectStatus.VALIDATING.value,
                ObjectStatus.FAILED.value,
            ):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "当前状态不能验证"
                )
            connection.execute(
                store.rule_definition.update()
                .where(
                    store.rule_definition.c.environment_id == scope["environment"],
                    store.rule_definition.c.organization_id == scope["organization"],
                    store.rule_definition.c.rule_id == rule_id,
                )
                .values(
                    status=ObjectStatus.READY.value,
                    validation_state=ValidationState.PASSED.value,
                    updated_at=now,
                )
            )
            self._audit(
                connection,
                context,
                resource_id=rule_id,
                event_type=operation,
                object_ref=f"ontology.business_rule/{rule_id}",
                object_version=version,
                evidence=[key],
            )
            view = self._rule_view(self._rule_row(connection, scope, rule_id, lock=True))
            self._remember(
                connection,
                context,
                operation=operation,
                key=key,
                digest=digest,
                resource_id=rule_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def publish_rule(
        self,
        context: TrustedExecutionContext,
        rule_id: str,
        body: PublishInput,
        key: str,
        *,
        expected_version: str | None = None,
    ) -> RuleView:
        operation = "business_rule.publish"
        self._require_action(context, operation)
        basis: dict[str, JsonValue] = {
            "rule_id": rule_id,
            "expected_version": expected_version,
            "executor_id": str(context.executor_id),
            "initiator_id": str(context.initiator_id),
            "purpose": context.purpose,
            "input": body.model_dump(mode="json"),
        }
        digest = parameter_digest(basis)
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._serialize_write(connection, scope, operation, key)
            replayed = self._replay(connection, context, operation, key, digest)
            if replayed is not None:
                return RuleView.model_validate(replayed)
            row = self._rule_row(connection, scope, rule_id, lock=True)
            if expected_version is not None and str(row["version"]) != expected_version:
                raise OntologyFailure(
                    409, OntologyFailureCode.CONFLICT.value, "规则版本已经变化"
                )
            if row["kind"] == RuleKind.ACTION.value:
                raise OntologyFailure(
                    409, OntologyFailureCode.DEPENDENCY.value, "动作需要核验原审批及前置条件"
                )
            if (
                row["status"] != ObjectStatus.READY.value
                or row["validation_state"] != ValidationState.PASSED.value
            ):
                raise OntologyFailure(
                    409, OntologyFailureCode.INVALID.value, "规则未通过验证，不能发布"
                )
            version = int(row["version"])
            connection.execute(
                store.rule_definition.update()
                .where(
                    store.rule_definition.c.environment_id == scope["environment"],
                    store.rule_definition.c.organization_id == scope["organization"],
                    store.rule_definition.c.rule_id == rule_id,
                )
                .values(status=ObjectStatus.PUBLISHED.value, updated_at=datetime.now(UTC))
            )
            mark_dependency_revalidation(connection, context, "RULE", UUID(rule_id))
            self._audit(
                connection,
                context,
                resource_id=rule_id,
                event_type=operation,
                object_ref=f"ontology.business_rule/{rule_id}",
                object_version=version,
                evidence=[key, body.impact_snapshot, body.review],
            )
            view = self._rule_view(self._rule_row(connection, scope, rule_id, lock=True))
            self._remember(
                connection,
                context,
                operation=operation,
                key=key,
                digest=digest,
                resource_id=rule_id,
                version=version,
                response=view.model_dump(mode="json"),
                request_basis=basis,
            )
            return view

    # 消费者、关系与影响

    def list_consumers(
        self, context: TrustedExecutionContext, resource_id: str
    ) -> ConsumerPage:
        self._require_action(context, "business_object.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.consumer).where(
                        store.consumer.c.environment_id == scope["environment"],
                        store.consumer.c.organization_id == scope["organization"],
                        store.consumer.c.resource_id == resource_id,
                    )
                )
                .mappings()
                .all()
            )
            items = [
                ConsumerView(
                    consumer_id=str(row["consumer_id"]),
                    resource_id=str(row["resource_id"]),
                    name=str(row["name"]),
                    kind=str(row["kind"]),
                    revision=str(row["revision"]),
                    impact=str(row["impact"]),
                )
                for row in rows
            ]
            return ConsumerPage(items=items, next_cursor=None)

    def list_relations(self, context: TrustedExecutionContext) -> RelationPage:
        self._require_action(context, "business_object.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.object_relation)
                    .where(
                        store.object_relation.c.environment_id == scope["environment"],
                        store.object_relation.c.organization_id == scope["organization"],
                    )
                    .order_by(store.object_relation.c.relation_id)
                )
                .mappings()
                .all()
            )
            items = [
                RelationView(
                    relation_id=str(row["relation_id"]),
                    subject_id=str(row["subject_id"]),
                    object_id=str(row["object_id"]),
                    relation_label=str(row["relation_label"]),
                    cardinality=str(row["cardinality"]),
                    constraint_text=str(row["constraint_text"]),
                    source_batch=str(row["source_batch"]),
                    status=str(row["status"]),
                    status_label=RELATION_LABELS[RelationStatus(str(row["status"]))],
                    valid_from=self._time(row["valid_from"]),
                    valid_until=(
                        None
                        if row["valid_until"] is None
                        else self._time(row["valid_until"])
                    ),
                )
                for row in rows
            ]
            return RelationPage(items=items, next_cursor=None)

    def impact(self, context: TrustedExecutionContext, resource_id: str) -> ImpactView:
        self._require_action(context, "business_object.read")
        with self.engine.connect() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.object_definition).where(
                        store.object_definition.c.environment_id == scope["environment"],
                        store.object_definition.c.organization_id == scope["organization"],
                        store.object_definition.c.object_id == resource_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise OntologyFailure(
                    404, OntologyFailureCode.UNAVAILABLE.value, "当前范围没有对应业务对象"
                )
            consumers = self.list_consumers(context, resource_id).items
            relations = [
                item
                for item in self.list_relations(context).items
                if item.subject_id == resource_id or item.object_id == resource_id
            ]
            return ImpactView(
                resource_id=resource_id,
                resource_name=str(row["name"]),
                current_version=str(row["version"]),
                consumers=consumers,
                relations=relations,
                open_work_count=0,
                compatible=True,
                compatibility_note="字段向后兼容",
            )
