from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from typing import Annotated, Any, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import MetaData, Table, insert, null, select
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.capability_models import (
    GrantDecisionInput,
    GrantEnableInput,
    GrantStateInput,
    GrantVerificationInput,
)
from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.identity_models import (
    AuthorizationEffectReceipt,
    AuthorizationSubjectKind,
    Error,
    ResourceAuthorizationInput,
    ResourceAuthorizationView,
    SeparationRule,
    State,
    Status,
    VerificationState,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.commands import ManagedCommand
from senly.identity.directory import (
    Authorize,
    CollectionAuthority,
    CurrentScope,
    IdentityDirectory,
)
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AuthenticatedIdentity,
    IdentityRecord,
    ResourceGrant,
    TrustedExecutionContext,
)
from senly.identity.organizations import RetentionPolicy, RetentionPolicySource
from senly.identity.separation import SeparationPolicySource, SeparationPolicyVersion

KIND = "resource-authorizations"
INITIATOR = "resource_authorization.create"
DECIDER = "resource_authorization.approve"
Mutate = Callable[
    [Connection, ResourceAuthorizationView, datetime, UUID, RetentionPolicy],
    ResourceAuthorizationView,
]
GRANT_EVENT = "identity.resource_grant.applied"
GRANT_REVOKED_EVENT = "identity.resource_grant.revoked"
GRANT_CONSUMER_PREFIX = "urn:senly:identity:principal:"


def scope_key(scope: SessionScope) -> dict[str, JsonValue]:
    return scope.model_dump(mode="json")


class EffectReceiptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    consumer_ref: Annotated[str, Field(max_length=256, min_length=1, pattern="\\S")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    state: State
    enforced_at: AwareDatetime | None = None
    verification_ref: UUID | None = None
    error: Error | None = None


class AccessVerificationCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    resource_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_record_ref: Annotated[str, Field(min_length=1, max_length=256)]
    definition_digest: str
    approved_scope_ref: UUID
    approved_expires_at: AwareDatetime
    policy_version: str
    requested_at: AwareDatetime


class AccessProof(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    definition_digest: str
    verification_ref: UUID
    source_check_ref: UUID
    verified_at: AwareDatetime
    expires_at: AwareDatetime


class AccessVerificationSource(Protocol):
    mode: str

    def verify(self, command: AccessVerificationCommand) -> AccessProof: ...

    def revalidate(
        self, connection: Connection, command: AccessVerificationCommand, proof: AccessProof
    ) -> None: ...


class SimulatedAccessVerificationSource:
    mode = "SIMULATED"

    def __init__(self, proofs: tuple[AccessProof, ...]) -> None:
        self.proofs: dict[tuple[UUID, UUID, UUID], AccessProof] = {}
        for proof in proofs:
            key = (proof.environment_id, proof.organization_id, proof.resource_id)
            if key in self.proofs:
                raise ValueError("访问核查凭据的资源重复")
            self.proofs[key] = proof.model_copy(deep=True)

    def publish(self, proof: AccessProof) -> None:
        self.proofs[(proof.environment_id, proof.organization_id, proof.resource_id)] = (
            proof.model_copy(deep=True)
        )

    def verify(self, command: AccessVerificationCommand) -> AccessProof:
        proof = self.proofs.get(
            (command.environment_id, command.organization_id, command.resource_id)
        )
        if proof is None:
            raise IdentityFailure(
                503, "ACCESS_VERIFICATION_UNAVAILABLE", "当前范围缺少访问核查凭据"
            )
        now = datetime.now(UTC)
        if (
            proof.definition_digest != command.definition_digest
            or not proof.verified_at <= now < proof.expires_at
            or proof.expires_at > command.approved_expires_at
        ):
            raise IdentityFailure(503, "ACCESS_VERIFICATION_STALE", "访问核查凭据已经失效")
        return proof

    def revalidate(
        self, connection: Connection, command: AccessVerificationCommand, proof: AccessProof
    ) -> None:
        if self.verify(command) != proof:
            raise IdentityFailure(503, "ACCESS_VERIFICATION_STALE", "当前访问核查来源已经变化")


class AccessRequestService:
    def __init__(
        self,
        directory: IdentityDirectory,
        audit: AuditStore,
        policies: RetentionPolicySource,
        verification: AccessVerificationSource,
        separation: SeparationPolicySource,
    ) -> None:
        if verification.mode != directory.authority.settings.mode:
            raise ValueError("访问核查来源与当前环境模式不符")
        if separation.mode != directory.authority.settings.mode:
            raise ValueError("职责核查政策来源与当前环境模式不符")
        self.directory = directory
        self.commands = ManagedCommand(directory, audit, policies)
        self.audit = audit
        self.verification = verification
        self.separation = separation
        self.resource = directory.resources[KIND]
        if self.resource.create_schema is None:
            raise ValueError("访问申请资源缺少创建输入Schema")
        self.create_schema: str = self.resource.create_schema
        metadata = MetaData(schema="identity")
        self.checks = Table("separation_check", metadata, autoload_with=directory.store.engine)
        self.snapshots = Table("consumer_snapshot", metadata, autoload_with=directory.store.engine)
        self.receipts = Table("effect_receipt", metadata, autoload_with=directory.store.engine)

    def _receipt_rows(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        resource_id: UUID,
        policy_version: str,
    ) -> list[RowMapping]:
        return list(
            connection.execute(
                select(self.receipts)
                .where(
                    self.receipts.c.environment_id == context.environment_id,
                    self.receipts.c.organization_id == context.organization_id,
                    self.receipts.c.grant_id == resource_id,
                    self.receipts.c.policy_version == int(policy_version),
                )
                .order_by(self.receipts.c.consumer_ref, self.receipts.c.receipt_version)
            ).mappings()
        )

    def _current_receipts(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        resource_id: UUID,
        policy_version: str,
    ) -> list[AuthorizationEffectReceipt]:
        latest: dict[str, RowMapping] = {}
        for row in self._receipt_rows(connection, context, resource_id, policy_version):
            latest[row["consumer_ref"]] = row
        receipts: list[AuthorizationEffectReceipt] = []
        for row in latest.values():
            receipts.append(
                AuthorizationEffectReceipt(
                    consumer_ref=row["consumer_ref"],
                    policy_version=str(row["policy_version"]),
                    state=State(row["state"]),
                    enforced_at=row["enforced_at"],
                    verification_ref=row["verification_ref"],
                    audit_event_id=row["audit_event_id"],
                    error=Error.model_validate(row["error"]) if row["error"] else None,
                )
            )
        return receipts

    def _consumer_principal(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
    ) -> tuple[UUID, IdentityRecord]:
        boundary = current.definition.boundary
        kind = boundary.subject_kind
        if kind not in (AuthorizationSubjectKind.EMPLOYEE, AuthorizationSubjectKind.SERVICE):
            raise IdentityFailure(
                409, "ACCESS_CONSUMER_UNSUPPORTED", "当前授权主体类型不能写入员工授权"
            )
        principal = UUID(str(boundary.subject_id))
        record = self.directory.store.read_principal_in_transaction(
            connection, context.environment_id, principal
        )
        if record is None or not record.enabled:
            raise IdentityFailure(403, "ACCESS_CONSUMER_UNAVAILABLE", "授权主体没有可用的员工身份")
        return principal, record

    def _grant_rows(
        self, current: ResourceAuthorizationView, principal: UUID
    ) -> list[ResourceGrant]:
        boundary = current.definition.boundary
        assert current.approved_expires_at is not None
        return [
            ResourceGrant(
                environment_id=current.environment_id,
                organization_id=current.organization_id,
                resource_id=boundary.resource_id,
                action=item.root,
                purpose=boundary.purpose,
                grant_id=current.resource_id,
                valid_from=boundary.valid_from,
                valid_until=current.approved_expires_at,
                revoked_at=None,
                approval_ref=current.resource_id,
            )
            for item in boundary.actions
        ]

    def _write_consumer_grants(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
        checked_at: datetime,
        policy: RetentionPolicy,
        *,
        effective: bool,
    ) -> UUID:
        principal, record = self._consumer_principal(connection, context, current)
        rows = self._grant_rows(current, principal)
        grant_ids = {row.grant_id for row in rows}
        present = {grant.grant_id for grant in record.grants}
        if effective and grant_ids & present:
            raise IdentityFailure(409, "ACCESS_EFFECT_CONFLICT", "员工当前授权已经包含该访问授权")
        if not effective and not grant_ids <= present:
            raise IdentityFailure(409, "ACCESS_EFFECT_CONFLICT", "员工当前授权不包含该访问授权")
        grants = (
            [*record.grants, *rows]
            if effective
            else [grant for grant in record.grants if grant.grant_id not in grant_ids]
        )
        updated = record.model_copy(
            update={
                "grants": grants,
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
        self.directory.store.put_identity_in_transaction(connection, updated)
        event_id = uuid4()
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=event_id,
                event_type=GRANT_EVENT if effective else GRANT_REVOKED_EVENT,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=checked_at,
                object_ref=(
                    f"urn:senly:identity:resource-grants:{current.resource_id}:"
                    f"{GRANT_CONSUMER_PREFIX}{principal}"
                ),
                object_version=updated.policy_version,
                outcome=Outcome.Succeeded,
                evidence_refs=[
                    EvidenceRef(root=f"urn:senly:identity:access-requests:{current.resource_id}")
                ],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
        return event_id

    def _record_grant_receipt(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
        consumer_ref: str,
        event_id: UUID,
        checked_at: datetime,
    ) -> None:
        assert current.policy_version is not None
        previous = [
            row
            for row in self._receipt_rows(
                connection, context, current.resource_id, current.policy_version
            )
            if row["consumer_ref"] == consumer_ref
        ]
        latest = previous[-1] if previous else None
        connection.execute(
            insert(self.receipts).values(
                receipt_id=uuid4(),
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                grant_id=current.resource_id,
                consumer_ref=consumer_ref,
                policy_version=int(current.policy_version),
                state=State.Applied.value,
                enforced_at=checked_at,
                verification_ref=event_id,
                audit_event_id=event_id,
                error=null(),
                recorded_at=checked_at,
                receipt_version=1 if latest is None else int(latest["receipt_version"]) + 1,
                supersedes_receipt_id=None if latest is None else latest["receipt_id"],
            )
        )

    def _select(
        self, connection: Connection, context: TrustedExecutionContext, resource_id: UUID
    ) -> ResourceAuthorizationView:
        payload = (
            connection.execute(
                select(self.directory.resource.c.payload).where(
                    self.directory.resource.c.environment_id == context.environment_id,
                    self.directory.resource.c.organization_id == context.organization_id,
                    self.directory.resource.c.resource_id == resource_id,
                    self.directory.resource.c.resource_kind == KIND,
                )
            )
            .mappings()
            .one_or_none()
        )
        if payload is None:
            raise IdentityFailure(
                404,
                "IDENTITY_RESOURCE_UNAVAILABLE",
                "当前范围没有该访问申请",
                RecoveryAction.READ_CURRENT,
            )
        view = ResourceAuthorizationView.model_validate(payload["payload"])
        if view.policy_version is None:
            return view
        receipts = self._current_receipts(connection, context, resource_id, view.policy_version)
        if [item.model_dump(mode="json") for item in receipts] == [
            item.model_dump(mode="json") for item in view.effect_receipts
        ]:
            return view
        return view.model_copy(update={"effect_receipts": receipts})

    def _apply(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        identity: AuthenticatedIdentity,
        *,
        action: str,
        operation: str,
        key: str,
        expected_version: str,
        payload: BaseModel,
        mutate: Mutate,
    ) -> ResourceAuthorizationView:
        digest = parameter_digest(
            {
                "resource_id": str(resource_id),
                "action": action,
                "expected_version": expected_version,
                "payload": payload.model_dump(mode="json"),
                "session_scope": scope_key(scope),
            }
        )
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=resource_id,
                action=action,
                operation=operation,
                key=key,
                code="RESOURCE_AUTHORIZATION",
                denial="当前范围没有该访问授权的操作权限",
            )
            self.directory.lock_directory_exclusive(connection, context, "resource-authorizations")
            checked_at = self.commands.recheck_after_lock(
                connection, context, scope, identity, resource_id, action, policy
            )
            prior = self.commands.prior(
                connection, context, operation, key, digest, ResourceAuthorizationView
            )
            if prior is not None:
                return prior
            current = self._select(connection, context, resource_id)
            if current.version != expected_version:
                raise IdentityFailure(
                    409,
                    "ACCESS_VERSION_CONFLICT",
                    "当前访问授权版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            if current.status is Status.Revoked:
                raise IdentityFailure(
                    409,
                    "ACCESS_STATE_CONFLICT",
                    "当前访问授权已经撤销，不能再次操作",
                    RecoveryAction.READ_CURRENT,
                )
            event_id = uuid4()
            view = mutate(connection, current, checked_at, event_id, policy)
            view = view.model_copy(
                update={"version": str(int(current.version) + 1), "updated_at": checked_at}
            )
            document = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(self.resource.view_schema, document)
            self.commands.update_resource(
                connection,
                context,
                view,
                document,
                kind=KIND,
                expected_version=expected_version,
                operation=operation,
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
                event_id=event_id,
            )
        return view

    def _separation_rule(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
        identity: AuthenticatedIdentity,
    ) -> tuple[SeparationPolicyVersion, SeparationRule]:
        policy = self.separation.read(
            connection, context, current.definition.separation_policy_ref, identity
        )
        if policy is None:
            raise IdentityFailure(
                503,
                "ACCESS_SEPARATION_UNAVAILABLE",
                "当前范围缺少有效的职责分离政策",
            )
        boundary = current.definition.boundary
        for rule in policy.rules:
            if (
                rule.initiator_action == INITIATOR
                and rule.decision_action == DECIDER
                and rule.scope_ref == boundary.scope_ref
            ):
                return policy, rule
        raise IdentityFailure(
            409,
            "ACCESS_SEPARATION_UNCOVERED",
            "职责分离政策没有覆盖当前资源范围",
        )

    def _record_separation_check(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
        checked_at: datetime,
        identity: AuthenticatedIdentity,
    ) -> UUID:
        policy, rule = self._separation_rule(connection, context, current, identity)
        applicant = current.requested_by
        decider = context.executor_id
        if rule.require_distinct_principals and applicant == decider:
            raise IdentityFailure(403, "ACCESS_SEPARATION_DENIED", "申请人不能审批本人申请")
        if not rule.require_distinct_principals and rule.approved_compatibility_ref is None:
            raise IdentityFailure(403, "ACCESS_SEPARATION_DENIED", "职责分离政策缺少兼容批准依据")
        check_id = uuid4()
        boundary = current.definition.boundary
        connection.execute(
            insert(self.checks).values(
                check_id=check_id,
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                grant_id=current.resource_id,
                rule_policy_version=int(policy.policy_version),
                rule_ref=str(policy.policy_ref),
                rule_digest=policy.policy_digest,
                applicant_id=applicant,
                decider_id=decider,
                actions=[action.root for action in boundary.actions],
                scope_ref=boundary.scope_ref,
                requested_scope_ref=boundary.scope_ref,
                purpose=boundary.purpose,
                outcome="Incompatible" if applicant == decider else "Compatible",
                checked_at=checked_at,
                evidence_ref=policy.source_ref,
            )
        )
        return check_id

    def _record_consumer_snapshot(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        current: ResourceAuthorizationView,
        checked_at: datetime,
    ) -> UUID:
        assert current.policy_version is not None
        principal, _ = self._consumer_principal(connection, context, current)
        required = f"{GRANT_CONSUMER_PREFIX}{principal}"
        receipts = {
            receipt.consumer_ref: receipt
            for receipt in self._current_receipts(
                connection, context, current.resource_id, current.policy_version
            )
        }
        consumers = [
            {
                "consumer_ref": ref,
                "policy_version": current.policy_version,
                "state": (receipts[ref].state.value if ref in receipts else State.Pending.value),
                "audit_event_id": (str(receipts[ref].audit_event_id) if ref in receipts else None),
            }
            for ref in sorted({required, *receipts})
        ]
        encoded = dumps(consumers, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        snapshot_id = uuid4()
        connection.execute(
            insert(self.snapshots).values(
                snapshot_id=snapshot_id,
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                grant_id=current.resource_id,
                policy_version=int(current.policy_version),
                digest=sha256(encoded.encode()).hexdigest(),
                consumers=consumers,
                consumer_count=len(consumers),
                created_by=context.executor_id,
                created_at=checked_at,
            )
        )
        return snapshot_id

    def register_effect_receipt(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: EffectReceiptInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id:
            raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "回执授权与当前记录不一致")
        if command.state is State.Pending:
            raise IdentityFailure(409, "ACCESS_RECEIPT_STATE_CONFLICT", "回执状态不能为待处理")
        if command.state is State.Applied:
            if command.enforced_at is None or command.verification_ref is None:
                raise IdentityFailure(
                    409, "ACCESS_RECEIPT_EVIDENCE_MISSING", "生效回执缺少执行时点或核查依据"
                )
        elif command.enforced_at is not None:
            raise IdentityFailure(
                409, "ACCESS_RECEIPT_STATE_CONFLICT", "未生效回执不能包含执行时点"
            )
        if command.state is State.Failed and command.error is None:
            raise IdentityFailure(409, "ACCESS_RECEIPT_EVIDENCE_MISSING", "失败回执缺少错误内容")
        digest = parameter_digest(
            {
                "resource_id": str(resource_id),
                "expected_version": expected_version,
                "receipt": command.model_dump(mode="json"),
                "session_scope": scope_key(scope),
            }
        )
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=resource_id,
                action="resource_authorization.effect",
                operation="resource_authorization.effect",
                key=key,
                code="RESOURCE_AUTHORIZATION",
                denial="当前范围没有登记授权效果回执的权限",
            )
            self.directory.lock_directory_exclusive(connection, context, "resource-authorizations")
            checked_at = self.commands.recheck_after_lock(
                connection,
                context,
                scope,
                identity,
                resource_id,
                "resource_authorization.effect",
                policy,
            )
            prior_view = self.commands.prior(
                connection,
                context,
                "resource_authorization.effect",
                key,
                digest,
                ResourceAuthorizationView,
            )
            if prior_view is not None:
                return prior_view
            current = self._select(connection, context, resource_id)
            if current.version != expected_version:
                raise IdentityFailure(
                    409,
                    "ACCESS_VERSION_CONFLICT",
                    "当前访问授权版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            if current.status is not Status.Approved:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请不处于已批准状态")
            if current.policy_version != command.policy_version:
                raise IdentityFailure(
                    409, "ACCESS_RECEIPT_VERSION_CONFLICT", "回执版本与当前授权版本不一致"
                )
            principal, _ = self._consumer_principal(connection, context, current)
            consumer_ref = f"{GRANT_CONSUMER_PREFIX}{principal}"
            if command.consumer_ref != consumer_ref:
                raise IdentityFailure(
                    403, "ACCESS_CONSUMER_DENIED", "回执消费方不是该授权的登记消费者"
                )
            if command.state is State.Applied:
                assert command.verification_ref is not None
                event = self.audit.get(connection, context, command.verification_ref)
                expected_ref = f"urn:senly:identity:resource-grants:{resource_id}:{consumer_ref}"
                if (
                    event.event_type != GRANT_EVENT
                    or event.object_ref != expected_ref
                    or event.outcome is not Outcome.Succeeded
                    or event.occurred_at != command.enforced_at
                ):
                    raise IdentityFailure(
                        409,
                        "ACCESS_RECEIPT_EVIDENCE_INVALID",
                        "生效回执缺少可信的授权执行记录",
                    )
                record = self.directory.store.read_principal_in_transaction(
                    connection, context.environment_id, principal
                )
                if record is None or not any(
                    grant.grant_id == resource_id for grant in record.grants
                ):
                    raise IdentityFailure(
                        409,
                        "ACCESS_RECEIPT_EVIDENCE_INVALID",
                        "员工当前授权不包含该访问授权",
                    )
            rows = self._receipt_rows(connection, context, resource_id, command.policy_version)
            latest: dict[str, RowMapping] = {}
            for row in rows:
                latest[row["consumer_ref"]] = row
            previous = latest.get(command.consumer_ref)
            if previous is not None and previous["state"] == State.Applied.value:
                raise IdentityFailure(
                    409, "ACCESS_RECEIPT_STATE_CONFLICT", "当前消费方的生效回执已经登记"
                )
            receipt_version = 1 if previous is None else int(previous["receipt_version"]) + 1
            event_id = self.commands.record_effect(
                connection,
                context,
                current,
                kind=KIND,
                operation="resource_authorization.effect",
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
            )
            connection.execute(
                insert(self.receipts).values(
                    receipt_id=uuid4(),
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    grant_id=resource_id,
                    consumer_ref=command.consumer_ref,
                    policy_version=int(command.policy_version),
                    state=command.state.value,
                    enforced_at=command.enforced_at,
                    verification_ref=command.verification_ref,
                    audit_event_id=event_id,
                    error=(command.error.model_dump(mode="json") if command.error else null()),
                    recorded_at=checked_at,
                    receipt_version=receipt_version,
                    supersedes_receipt_id=None if previous is None else previous["receipt_id"],
                )
            )
            receipts = self._current_receipts(
                connection, context, resource_id, command.policy_version
            )
        return current.model_copy(update={"effect_receipts": receipts})

    def create(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        definition: ResourceAuthorizationInput,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if definition.boundary.subject_id != context.executor_id:
            raise IdentityFailure(403, "ACCESS_SUBJECT_DENIED", "只能为当前员工申请访问")
        if definition.approver_id == context.executor_id:
            raise IdentityFailure(403, "ACCESS_SEPARATION_DENIED", "申请人不能审批本人申请")
        self.directory.schemas.validate_reference(
            self.create_schema, definition.model_dump(mode="json")
        )
        digest = parameter_digest(
            {
                "definition": definition.model_dump(mode="json"),
                "session_scope": scope_key(scope),
            }
        )
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=context.organization_id,
                action="resource_authorization.create",
                operation="resource_authorization.create",
                key=key,
                code="RESOURCE_AUTHORIZATION",
                denial="当前范围没有创建访问申请的权限",
            )
            self.directory.lock_directory_exclusive(connection, context, "resource-authorizations")
            checked_at = self.commands.recheck_after_lock(
                connection,
                context,
                scope,
                identity,
                context.organization_id,
                "resource_authorization.create",
                policy,
            )
            prior = self.commands.prior(
                connection,
                context,
                "resource_authorization.create",
                key,
                digest,
                ResourceAuthorizationView,
            )
            if prior is not None:
                return prior
            resource_id = uuid4()
            payload: dict[str, Any] = {
                "grant_id": str(resource_id),
                "definition": definition.model_dump(mode="json"),
                "environment_id": str(context.environment_id),
                "organization_id": str(context.organization_id),
                "resource_id": str(resource_id),
                "version": "1",
                "created_by": str(context.executor_id),
                "created_at": checked_at.isoformat(),
                "updated_at": checked_at.isoformat(),
                "requested_by": str(context.executor_id),
                "requested_at": checked_at.isoformat(),
                "status": Status.Pending.value,
                "effective": False,
                "policy_version": context.policy_version,
                "decision_ref": None,
                "decided_by": None,
                "decided_at": None,
                "approved_scope_ref": None,
                "approved_expires_at": None,
                "verification_state": VerificationState.NOT_RUN.value,
                "verification_ref": None,
                "separation_check_ref": None,
                "source_check_ref": None,
                "revocation_ref": None,
                "revoked_at": None,
                "consumer_set_snapshot_ref": None,
                "effect_receipts": [],
            }
            self.directory.schemas.validate_reference(self.resource.view_schema, payload)
            view = ResourceAuthorizationView.model_validate(payload)
            self.commands.insert_resource(
                connection,
                context,
                view,
                payload,
                kind=KIND,
                operation="resource_authorization.create",
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
            )
        return view

    def approve(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: GrantDecisionInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id or command.resource_revision != expected_version:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "批准内容与当前申请不一致")

        def mutate(
            connection: Connection,
            current: ResourceAuthorizationView,
            checked_at: datetime,
            event_id: UUID,
            policy: RetentionPolicy,
        ) -> ResourceAuthorizationView:
            if current.status != Status.Pending:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请不处于待审批状态")
            if context.executor_id == current.requested_by:
                raise IdentityFailure(403, "ACCESS_SEPARATION_DENIED", "申请人不能审批本人申请")
            if command.request_version != current.version:
                raise IdentityFailure(409, "ACCESS_VERSION_CONFLICT", "批准请求版本已经变化")
            if command.decision.value == "APPROVE":
                if command.scope_ref is None or command.expires_at is None:
                    raise IdentityFailure(
                        409, "ACCESS_APPROVAL_MISMATCH", "批准请求缺少范围或有效期"
                    )
                boundary = current.definition.boundary
                if command.scope_ref != boundary.scope_ref:
                    raise IdentityFailure(
                        409, "ACCESS_APPROVAL_MISMATCH", "批准范围与原申请范围不一致"
                    )
                if not (
                    boundary.valid_from <= command.expires_at
                    and command.expires_at <= boundary.expires_at
                ):
                    raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "批准期限超出原申请期限")
                check_ref = self._record_separation_check(
                    connection, context, current, checked_at, identity
                )
                return current.model_copy(
                    update={
                        "status": Status.Approved,
                        "decision_ref": event_id,
                        "decided_by": context.executor_id,
                        "decided_at": checked_at,
                        "approved_scope_ref": command.scope_ref,
                        "approved_expires_at": command.expires_at,
                        "policy_version": context.policy_version,
                        "separation_check_ref": check_ref,
                    }
                )
            return current.model_copy(
                update={
                    "status": Status.Rejected,
                    "decision_ref": event_id,
                    "decided_by": context.executor_id,
                    "decided_at": checked_at,
                }
            )

        return self._apply(
            context,
            scope,
            resource_id,
            identity,
            action="resource_authorization.approve",
            operation="resource_authorization.approve",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def verify(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: GrantVerificationInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id or command.request_version != expected_version:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "核查请求与当前申请不一致")
        with self.directory.store.transaction() as connection:
            self.directory.require_current(
                connection,
                context,
                resource_id,
                "resource_authorization.verify",
                authenticated_identity=identity,
            )
            current = self._select(connection, context, resource_id)
        if current.status != Status.Approved or current.approved_scope_ref is None:
            raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请尚未批准")
        if current.approved_scope_ref != command.scope_ref:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "核查范围与批准范围不一致")
        assert current.approved_expires_at is not None
        assert current.policy_version is not None
        verification_command = AccessVerificationCommand(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            resource_id=resource_id,
            resource_version=expected_version,
            source_record_ref=str(command.profile_ref),
            definition_digest=parameter_digest(current.definition.model_dump(mode="json")),
            approved_scope_ref=current.approved_scope_ref,
            approved_expires_at=current.approved_expires_at,
            policy_version=current.policy_version,
            requested_at=datetime.now(UTC),
        )
        proof = self.verification.verify(verification_command)

        def mutate(
            connection: Connection,
            current: ResourceAuthorizationView,
            checked_at: datetime,
            event_id: UUID,
            policy: RetentionPolicy,
        ) -> ResourceAuthorizationView:
            if current.status != Status.Approved:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请不处于已批准状态")
            if current.approved_scope_ref != command.scope_ref:
                raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "核查范围与批准范围不一致")
            if (
                parameter_digest(current.definition.model_dump(mode="json"))
                != verification_command.definition_digest
                or current.approved_expires_at != verification_command.approved_expires_at
                or current.policy_version != verification_command.policy_version
            ):
                raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "当前批准内容已经变化")
            self.verification.revalidate(connection, verification_command, proof)
            return current.model_copy(
                update={
                    "verification_state": VerificationState.Passed,
                    "verification_ref": proof.verification_ref,
                    "source_check_ref": proof.source_check_ref,
                }
            )

        return self._apply(
            context,
            scope,
            resource_id,
            identity,
            action="resource_authorization.verify",
            operation="resource_authorization.verify",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def enable(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: GrantEnableInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id or command.request_version != expected_version:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "启用请求与当前申请不一致")

        def mutate(
            connection: Connection,
            current: ResourceAuthorizationView,
            checked_at: datetime,
            event_id: UUID,
            policy: RetentionPolicy,
        ) -> ResourceAuthorizationView:
            if current.status != Status.Approved:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请不处于已批准状态")
            if current.verification_state != VerificationState.Passed:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请尚未通过核查")
            if (
                current.verification_ref != command.verification_ref
                or current.approved_scope_ref != command.scope_ref
            ):
                raise IdentityFailure(
                    409,
                    "ACCESS_APPROVAL_MISMATCH",
                    "启用凭据与批准记录不一致"
                    f"（核查引用 {current.verification_ref} / {command.verification_ref}，"
                    f"范围 {current.approved_scope_ref} / {command.scope_ref}）",
                )
            if current.approved_expires_at is None or current.approved_expires_at <= checked_at:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "批准有效期已经结束")
            boundary = current.definition.boundary
            if not boundary.valid_from <= checked_at < boundary.expires_at:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "访问申请有效期已经结束")
            assert current.policy_version is not None
            principal, _ = self._consumer_principal(connection, context, current)
            consumer_ref = f"{GRANT_CONSUMER_PREFIX}{principal}"
            grant_event = self._write_consumer_grants(
                connection, context, current, checked_at, policy, effective=True
            )
            self._record_grant_receipt(
                connection, context, current, consumer_ref, grant_event, checked_at
            )
            applied = self._current_receipts(
                connection, context, resource_id, current.policy_version
            )
            if not any(
                receipt.consumer_ref == consumer_ref
                and receipt.state is State.Applied
                and receipt.verification_ref is not None
                for receipt in applied
            ):
                raise IdentityFailure(
                    409, "ACCESS_EFFECT_MISSING", "当前访问授权缺少已生效的消费者回执"
                )
            return current.model_copy(
                update={
                    "effective": True,
                    "effect_receipts": applied,
                }
            )

        return self._apply(
            context,
            scope,
            resource_id,
            identity,
            action="resource_authorization.enable",
            operation="resource_authorization.enable",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def disable(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: GrantStateInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id or command.request_version != expected_version:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "停用请求与当前申请不一致")

        def mutate(
            connection: Connection,
            current: ResourceAuthorizationView,
            checked_at: datetime,
            event_id: UUID,
            policy: RetentionPolicy,
        ) -> ResourceAuthorizationView:
            if current.status != Status.Approved or not current.effective:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问授权不处于生效状态")
            if current.approved_scope_ref != command.scope_ref:
                raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "停用范围与批准范围不一致")
            self._write_consumer_grants(
                connection, context, current, checked_at, policy, effective=False
            )
            return current.model_copy(update={"effective": False})

        return self._apply(
            context,
            scope,
            resource_id,
            identity,
            action="resource_authorization.disable",
            operation="resource_authorization.disable",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def revoke(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: GrantStateInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> ResourceAuthorizationView:
        if command.grant_id != resource_id or command.request_version != expected_version:
            raise IdentityFailure(409, "ACCESS_APPROVAL_MISMATCH", "撤销请求与当前申请不一致")

        def mutate(
            connection: Connection,
            current: ResourceAuthorizationView,
            checked_at: datetime,
            event_id: UUID,
            policy: RetentionPolicy,
        ) -> ResourceAuthorizationView:
            if current.status != Status.Approved:
                raise IdentityFailure(409, "ACCESS_STATE_CONFLICT", "当前访问申请不处于已批准状态")
            self._write_consumer_grants(
                connection, context, current, checked_at, policy, effective=False
            )
            snapshot_ref = self._record_consumer_snapshot(connection, context, current, checked_at)
            return current.model_copy(
                update={
                    "status": Status.Revoked,
                    "effective": False,
                    "revocation_ref": event_id,
                    "revoked_at": checked_at,
                    "consumer_set_snapshot_ref": snapshot_ref,
                }
            )

        return self._apply(
            context,
            scope,
            resource_id,
            identity,
            action="resource_authorization.revoke",
            operation="resource_authorization.revoke",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )


def install_access_requests(
    application: FastAPI,
    service: AccessRequestService,
    collection_authority: CollectionAuthority,
    current_scope: CurrentScope,
    authorize: Authorize,
) -> None:
    router = APIRouter(prefix="/api/v1")

    def context_for(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
        return authorize(request, resource_id, action)

    def identity_for(
        request: Request, context: TrustedExecutionContext, credentials: object
    ) -> AuthenticatedIdentity:
        identity = service.directory.authority.authenticate(
            request,
            credentials,  # type: ignore[arg-type]
        )
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
        return identity

    @router.post(
        "/resource-authorizations",
        response_model=ResourceAuthorizationView,
        status_code=201,
        operation_id="createResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.create",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 409, 422, 503)},
    )
    def create(
        request: Request,
        response: Response,
        definition: ResourceAuthorizationInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        context = collection_authority(request, "resource_authorization.create")
        identity = identity_for(request, context, credentials)
        result = service.create(context, current_scope(request), definition, key, identity)
        response.headers["ETag"] = '"' + result.version + '"'
        return result

    def dispatch(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: BaseModel,
        key: str,
        if_match: str,
        credentials: HTTPAuthorizationCredentials | None,
        permission: str,
        apply: Callable[..., ResourceAuthorizationView],
    ) -> ResourceAuthorizationView:
        context = context_for(request, resource_id, permission)
        identity = identity_for(request, context, credentials)
        result = apply(
            context,
            current_scope(request),
            resource_id,
            command,
            if_match[1:-1],
            key,
            identity,
        )
        response.headers["ETag"] = '"' + result.version + '"'
        return result

    @router.post(
        "/resource-authorizations/{resource_id}/approve",
        response_model=ResourceAuthorizationView,
        status_code=200,
        operation_id="approveResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.approve",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def approve(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: GrantDecisionInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.approve",
            service.approve,
        )

    @router.post(
        "/resource-authorizations/{resource_id}/verify",
        response_model=ResourceAuthorizationView,
        status_code=202,
        operation_id="verifyResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.verify",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def verify(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: GrantVerificationInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.verify",
            service.verify,
        )

    @router.post(
        "/resource-authorizations/{resource_id}/enable",
        response_model=ResourceAuthorizationView,
        status_code=200,
        operation_id="enableResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.enable",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def enable(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: GrantEnableInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.enable",
            service.enable,
        )

    @router.post(
        "/resource-authorizations/{resource_id}/disable",
        response_model=ResourceAuthorizationView,
        status_code=200,
        operation_id="disableResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.disable",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def disable(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: GrantStateInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.disable",
            service.disable,
        )

    @router.post(
        "/resource-authorizations/{resource_id}/revoke",
        response_model=ResourceAuthorizationView,
        status_code=200,
        operation_id="revokeResourceAuthorization",
        openapi_extra={
            "x-permission": "resource_authorization.revoke",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def revoke(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: GrantStateInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.revoke",
            service.revoke,
        )

    @router.post(
        "/resource-authorizations/{resource_id}/effect-receipts",
        response_model=ResourceAuthorizationView,
        status_code=202,
        operation_id="registerResourceAuthorizationEffect",
        openapi_extra={
            "x-permission": "resource_authorization.effect",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getResourceAuthorization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def register_effect(
        request: Request,
        response: Response,
        resource_id: UUID,
        command: EffectReceiptInput,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceAuthorizationView:
        return dispatch(
            request,
            response,
            resource_id,
            command,
            key,
            if_match,
            credentials,
            "resource_authorization.effect",
            service.register_effect_receipt,
        )

    application.include_router(router)
