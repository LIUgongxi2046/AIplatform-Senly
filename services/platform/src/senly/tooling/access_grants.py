from datetime import UTC, datetime
from typing import Literal, cast
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import insert, text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.capability_models import (
    AccessGrantPage,
    AccessGrantRequestInput,
    AccessGrantVerificationRunInput,
    AccessGrantView,
    Decision,
    EnforcementState,
    GrantDecisionInput,
    GrantEnableInput,
    GrantStateInput,
    GrantStatus,
    GrantVerificationInput,
    VerificationState,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest
from senly.identity.organizations import RetentionPolicy, RetentionPolicySource
from senly.runtime.cursors import CursorCodec
from senly.tooling.access_grant_authority import AccessGrantAuthority, SourceAccess
from senly.tooling.access_grant_store import AccessGrantStore
from senly.tooling.access_grant_verification import AccessGrantVerificationScheduler


class AccessGrantService:
    def __init__(
        self,
        engine: Engine,
        authority: AccessGrantAuthority,
        audit: AuditStore,
        retention: RetentionPolicySource,
        verification: AccessGrantVerificationScheduler | None = None,
    ) -> None:
        if retention.mode != authority.directory.authority.settings.mode:
            raise ValueError("审计政策来源与访问授权运行环境不符")
        self.engine = engine
        self.authority = authority
        self.audit = audit
        self.retention = retention
        self.store = AccessGrantStore(engine)
        self.verification = verification

    def set_scope(self, connection: Connection, access: SourceAccess) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(access.context.environment_id),
                "organization": str(access.context.organization_id),
            },
        )

    def retention_policy(self, access: SourceAccess, now: datetime) -> RetentionPolicy:
        policy = self.retention.current(access.context)
        if (
            policy.environment_id != access.context.environment_id
            or policy.organization_id != access.context.organization_id
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def append_audit(
        self,
        connection: Connection,
        access: SourceAccess,
        view: AccessGrantView,
        operation: str,
        now: datetime,
        retention: RetentionPolicy,
        evidence: tuple[str, ...] = (),
        *,
        event_id: UUID | None = None,
        run_id: UUID | None = None,
        step_id: UUID | None = None,
    ) -> None:
        self.audit.append(
            connection,
            access.context,
            AuditEventDraft(
                event_id=event_id or uuid4(),
                resource_id=view.grant_id,
                event_type="access_grant." + operation,
                run_id=run_id,
                step_id=step_id,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=now,
                object_ref=f"access-grant:{view.grant_id}",
                object_version=view.version,
                outcome=Outcome.Succeeded,
                evidence_refs=[
                    EvidenceRef(root=f"authorization-role:{view.definition.policy_ref}"),
                    *(EvidenceRef(root=item) for item in evidence),
                ],
                retention_policy_id=retention.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def read(self, access: SourceAccess, grant_id: UUID) -> AccessGrantView:
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, "read")
            return self._read_authorized(connection, access, "read", grant_id)

    def _read_authorized(
        self, connection: Connection, access: SourceAccess, operation: str, grant_id: UUID
    ) -> AccessGrantView:
        context = access.context
        current = self.store.read(
            connection, context.environment_id, context.organization_id, grant_id
        )
        if current is None:
            raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
        if (
            operation in {"disable", "revoke"}
            or current.status == GrantStatus.Revoked
            or (operation == "read" and current.enforcement_state == EnforcementState.DISABLED)
        ):
            self.authority.targets.require_permission(
                connection, context, access.identity, current.definition
            )
        else:
            self.authority.revalidate(
                connection, access, operation, current.definition, current.requested_by
            )
        effective = self.store.enable_applied(connection, current, datetime.now(UTC))
        return current.model_copy(update={"effective": effective})

    def list(
        self,
        access: SourceAccess,
        cursors: CursorCodec,
        *,
        resource_id: UUID | None,
        consumer_id: UUID | None,
        status: GrantStatus | None,
        cursor: str | None,
        limit: int,
    ) -> AccessGrantPage:
        context = access.context
        scope_version = access.scope.scope_version if access.scope is not None else None
        filters = parameter_digest({
            "resource": "access-grants",
            "resource_id": None if resource_id is None else str(resource_id),
            "consumer_id": None if consumer_id is None else str(consumer_id),
            "status": None if status is None else status.value,
            "purpose": context.purpose,
            "initiator": str(context.initiator_id),
            "initiator_policy_version": context.initiator_policy_version,
            "delegation_id": None if context.delegation_id is None else str(context.delegation_id),
            "session_scope_id": None if access.scope is None else str(access.scope.scope_id),
        })
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            record = self.authority.require_current(connection, access, "read")
            position = (
                None if cursor is None else cursors.decode_page(
                    cursor, context, filters, scope_version=scope_version
                )
            )
            as_of = datetime.now(UTC) if position is None else position.as_of
            directory = self.authority.directory
            kinds = {"api.read": "API", "tool.read": "TOOL"}
            visible_resources: set[tuple[str, UUID]] = set()
            for grant in record.grants:
                if grant.action not in kinds or (
                    resource_id is not None and grant.resource_id != resource_id
                ):
                    continue
                authorization = directory.authority.check_authorization(
                    record,
                    AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=grant.resource_id,
                        action=grant.action,
                        purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ),
                    lambda issuer, subject: directory.store.read_identity_in_transaction(
                        connection, issuer, subject, restricted_locks=True
                    ),
                )
                if not isinstance(authorization, IdentityFailure):
                    visible_resources.add((kinds[grant.action], grant.resource_id))
            items = self.store.list_current(
                connection,
                context.environment_id,
                context.organization_id,
                resource_id=resource_id,
                consumer_id=consumer_id,
                status=None if status is None else status.value,
                as_of=as_of,
                before=None if position is None else (position.created_at, position.run_id),
                limit=limit,
                visible_resources=visible_resources,
            )
            checked_at = datetime.now(UTC)
            items = [
                item.model_copy(update={
                    "effective": self.store.enable_applied(connection, item, checked_at),
                })
                for item in items
            ]
        page = items[:limit]
        next_cursor = None
        if len(items) > limit:
            last = page[-1]
            next_cursor = cursors.page(
                context, filters, last.created_at, last.grant_id, as_of, scope_version=scope_version
            )
        return AccessGrantPage(items=page, next_cursor=next_cursor, as_of=as_of)

    def create(
        self, access: SourceAccess, definition: AccessGrantRequestInput, key: str
    ) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权请求标识无效")
        self.authority.directory.schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantRequestInput",
            definition.model_dump(mode="json"),
        )
        digest = parameter_digest(
            {
                "definition": definition.model_dump(mode="json"),
                "initiator_id": str(access.context.initiator_id),
            }
        )
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, "create")
            previous = self.store.previous(
                connection,
                access.context.environment_id,
                access.context.organization_id,
                access.context.executor_id,
                "create",
                key,
                digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, "create", previous.grant_id)
            self.authority.revalidate(
                connection, access, "create", definition, access.context.initiator_id
            )
            now = datetime.now(UTC)
            policy = self.retention_policy(access, now)
            view = AccessGrantView(
                environment_id=access.context.environment_id,
                organization_id=access.context.organization_id,
                grant_id=uuid4(),
                version="1",
                created_at=now,
                created_by=access.context.executor_id,
                updated_at=now,
                definition=definition,
                requested_by=access.context.initiator_id,
                requested_at=None,
                request_ref=uuid4(),
                status=GrantStatus.Draft,
                enforcement_state=EnforcementState.DISABLED,
                verification_state=VerificationState.NOT_RUN,
                verification_ref=None,
                effective=False,
                decision_ref=None,
                decided_by=None,
                decided_at=None,
                approved_scope_ref=None,
                approved_expires_at=None,
                policy_version=None,
                revocation_ref=None,
                revoked_by=None,
                revoked_at=None,
                superseded_by=None,
            )
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                view.model_dump(mode="json"),
            )
            self.authority.revalidate(
                connection, access, "create", definition, access.context.initiator_id
            )
            if self.retention_policy(access, datetime.now(UTC)) != policy:
                raise IdentityFailure(409, "AUDIT_POLICY_CHANGED", "当前审计保留政策已经变化")
            self.store.append(
                connection, view, access.context.executor_id, "create", key, digest, now, None
            )
            self.append_audit(connection, access, view, "create", now, policy)
            return view

    def request(self, access: SourceAccess, command: GrantStateInput, key: str) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权请求标识无效")
        digest = parameter_digest(cast(dict[str, JsonValue], command.model_dump(mode="json")))
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, "request")
            previous = self.store.previous(
                connection,
                access.context.environment_id,
                access.context.organization_id,
                access.context.executor_id,
                "request",
                key,
                digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, "request", previous.grant_id)
            current = self.store.read(
                connection,
                access.context.environment_id,
                access.context.organization_id,
                command.grant_id,
                lock=True,
            )
            if current is None:
                raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
            if current.version != command.request_version:
                raise IdentityFailure(409, "ACCESS_GRANT_VERSION_CHANGED", "访问授权版本已经变化")
            if (
                current.status != GrantStatus.Draft
                or current.requested_by != access.context.initiator_id
                or current.definition.scope_ref != command.scope_ref
                or current.definition.policy_ref != command.policy_ref
            ):
                raise IdentityFailure(
                    403, "ACCESS_GRANT_REQUEST_DENIED", "申请主体、状态或范围无效"
                )
            self.authority.revalidate(
                connection, access, "request", current.definition, current.requested_by
            )
            now = datetime.now(UTC)
            policy = self.retention_policy(access, now)
            updated = AccessGrantView.model_validate(
                {
                    **current.model_dump(mode="json"),
                    "version": str(int(current.version) + 1),
                    "updated_at": now,
                    "requested_at": now,
                    "status": "Pending",
                }
            )
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                updated.model_dump(mode="json"),
            )
            self.authority.revalidate(
                connection, access, "request", current.definition, current.requested_by
            )
            if self.retention_policy(access, datetime.now(UTC)) != policy:
                raise IdentityFailure(409, "AUDIT_POLICY_CHANGED", "当前审计保留政策已经变化")
            self.store.append(
                connection,
                updated,
                access.context.executor_id,
                "request",
                key,
                digest,
                now,
                current.version,
                reason=command.reason,
            )
            self.append_audit(connection, access, updated, "request", now, policy)
            return updated

    def verify(
        self, access: SourceAccess, command: GrantVerificationInput, key: str
    ) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权核查标识无效")
        if self.verification is None:
            raise IdentityFailure(503, "ACCESS_VERIFICATION_UNAVAILABLE", "核查任务服务尚未配置")
        context = access.context
        digest = parameter_digest(command.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, "verify")
            previous = self.store.previous(
                connection, context.environment_id, context.organization_id, context.executor_id,
                "verify", key, digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, "verify", previous.grant_id)
            current = self.store.read(
                connection, context.environment_id, context.organization_id, command.grant_id,
                lock=True,
            )
            if current is None:
                raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
            if current.version != command.request_version:
                raise IdentityFailure(409, "ACCESS_GRANT_VERSION_CHANGED", "访问授权版本已经变化")
            if (
                current.status != GrantStatus.Approved
                or current.approved_scope_ref != command.scope_ref
                or current.approved_expires_at is None
                or current.approved_expires_at <= datetime.now(UTC)
                or current.enforcement_state != EnforcementState.DISABLED
                or current.verification_state in {
                    VerificationState.Pending, VerificationState.Passed,
                }
            ):
                raise IdentityFailure(
                    409, "ACCESS_VERIFY_STATE_CONFLICT", "当前批准状态不能提交核查"
                )
            sources = self.authority.revalidate(
                connection, access, "verify", current.definition, current.requested_by
            )
            if (
                current.policy_version is None
                or sources.policy.role.policy_version != current.policy_version.root
            ):
                raise IdentityFailure(409, "ACCESS_GRANT_SOURCE_CHANGED", "批准的政策版本已经变化")
            profile = self.authority.read_verification_profile(
                connection, access, current.definition, command.profile_ref
            )
            now = datetime.now(UTC)
            if current.approved_expires_at <= now:
                raise IdentityFailure(409, "ACCESS_VERIFY_STATE_CONFLICT", "批准有效期已经结束")
            retention = self.retention_policy(access, now)
            pending = current.model_copy(update={
                "version": str(int(current.version) + 1),
                "updated_at": now,
                "verification_state": VerificationState.Pending,
                "verification_ref": None,
            })
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                pending.model_dump(mode="json"),
            )
            self.store.append(
                connection, pending, context.executor_id, "verify", key, digest, now,
                current.version,
            )
            run_id, step_id, job_id = self.verification.schedule(
                connection, context, pending, command, profile, now
            )
            connection.execute(
                insert(self.store.verification_request).values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    grant_id=pending.grant_id,
                    request_version=int(pending.version),
                    profile_ref=command.profile_ref,
                    scope_ref=command.scope_ref,
                    requested_by=context.executor_id,
                    requested_at=now,
                    runtime_environment_id=context.environment_id,
                    runtime_organization_id=context.organization_id,
                    run_id=run_id,
                    step_id=step_id,
                    job_id=job_id,
                )
            )
            self.append_audit(
                connection, access, pending, "verify", now, retention,
                (f"asset-revision:{command.profile_ref}",), run_id=run_id, step_id=step_id,
            )
            return pending

    def enable(
        self, access: SourceAccess, command: GrantEnableInput, key: str
    ) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权启用标识无效")
        context = access.context
        digest = parameter_digest(command.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, "enable")
            previous = self.store.previous(
                connection, context.environment_id, context.organization_id, context.executor_id,
                "enable", key, digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, "enable", previous.grant_id)
            current = self.store.read(
                connection, context.environment_id, context.organization_id, command.grant_id,
                lock=True,
            )
            if current is None:
                raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
            if current.version != command.request_version:
                raise IdentityFailure(409, "ACCESS_GRANT_VERSION_CHANGED", "访问授权版本已经变化")
            if (
                current.status != GrantStatus.Approved
                or current.enforcement_state != EnforcementState.DISABLED
                or current.verification_state != VerificationState.Passed
                or current.verification_ref != command.verification_ref
                or current.approved_scope_ref != command.scope_ref
                or current.definition.policy_ref != command.policy_ref
                or current.policy_version is None
                or current.decision_ref is None
                or current.approved_expires_at is None
            ):
                raise IdentityFailure(
                    409, "ACCESS_ENABLE_STATE_CONFLICT", "当前批准和核查结果不能启用授权"
                )
            policy_version = current.policy_version.root
            sources = self.authority.revalidate(
                connection, access, "enable", current.definition, current.requested_by
            )
            proof = connection.execute(text(
                "SELECT v.profile_ref,v.profile_version,v.profile_digest,v.approved_policy_version,"
                "v.approved_expires_at,v.expires_at,v.scope_ref,v.source_kind,v.source_resource_id,"
                "v.source_resource_version,v.definition_digest,q.run_id,q.step_id,r.input "
                "FROM tooling.access_grant_verification v "
                "JOIN tooling.access_grant_verification_request q USING "
                "(environment_id,organization_id,grant_id,request_version,profile_ref,scope_ref) "
                "JOIN runtime.run r ON (r.environment_id,r.organization_id,r.run_id)="
                "(q.runtime_environment_id,q.runtime_organization_id,q.run_id) "
                "JOIN runtime.step s ON (s.environment_id,s.organization_id,s.run_id,s.step_id)="
                "(r.environment_id,r.organization_id,r.run_id,q.step_id) "
                "JOIN runtime.job j ON (j.environment_id,j.organization_id,j.run_id,j.job_id)="
                "(r.environment_id,r.organization_id,r.run_id,q.job_id) "
                "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                "AND v.grant_id=:grant AND v.verification_ref=:verification "
                "AND r.status='Succeeded' AND s.status='Succeeded' "
                "AND s.result_ref=v.verification_ref AND j.status='Completed'"
            ), {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
                "grant": current.grant_id,
                "verification": command.verification_ref,
            }).mappings().one_or_none()
            if proof is None:
                raise IdentityFailure(409, "ACCESS_ENABLE_PROOF_CHANGED", "独立核查结果不可用")
            inputs = AccessGrantVerificationRunInput.model_validate(proof["input"]["variables"])
            profile = self.authority.read_verification_profile(
                connection, access, current.definition, proof["profile_ref"], operation="enable"
            )
            now = datetime.now(UTC)
            if (
                not sources.target.available
                or sources.policy.role.policy_version != policy_version
                or proof["approved_policy_version"] != int(policy_version)
                or proof["approved_expires_at"] != current.approved_expires_at
                or current.approved_expires_at <= now
                or proof["expires_at"] <= now
                or proof["scope_ref"] != command.scope_ref
                or proof["source_kind"] != current.definition.resource_kind.value
                or proof["source_resource_id"] != sources.target.resource_id
                or proof["source_resource_version"] != int(sources.target.revision)
                or proof["definition_digest"] != parameter_digest(
                    current.definition.model_dump(mode="json")
                )
                or inputs.approval_ref != current.decision_ref
                or profile.revision.revision != str(proof["profile_version"])
                or profile.content.checksum != proof["profile_digest"]
            ):
                raise IdentityFailure(
                    409, "ACCESS_ENABLE_PROOF_CHANGED", "核查结果与当前批准、资源或配置不一致"
                )
            retention = self.retention_policy(access, now)
            enabled = current.model_copy(update={
                "version": str(int(current.version) + 1),
                "updated_at": now,
                "enforcement_state": EnforcementState.ENABLED,
            })
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                enabled.model_dump(mode="json"),
            )
            self.store.append(
                connection, enabled, context.executor_id, "enable", key, digest, now,
                current.version, reason=command.reason,
            )
            audit_event_id = uuid4()
            receipt_id = self.store.append_pending_receipt(
                connection, enabled, "ENABLE", audit_event_id, now
            )
            self.append_audit(
                connection, access, enabled, "enable", now, retention,
                (f"access-grant-verification:{command.verification_ref}",
                 f"access-grant-consumer-receipt:{receipt_id}"),
                event_id=audit_event_id, run_id=proof["run_id"], step_id=proof["step_id"],
            )
            return enabled

    def withdraw(
        self,
        access: SourceAccess,
        command: GrantStateInput,
        key: str,
        operation: Literal["disable", "revoke"],
    ) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权变更标识无效")
        context = access.context
        digest = parameter_digest(command.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            self.authority.require_current(connection, access, operation)
            previous = self.store.previous(
                connection, context.environment_id, context.organization_id, context.executor_id,
                operation, key, digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, operation, previous.grant_id)
            current = self.store.read(
                connection, context.environment_id, context.organization_id, command.grant_id,
                lock=True,
            )
            if current is None:
                raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
            self.authority.targets.require_permission(
                connection, context, access.identity, current.definition
            )
            if current.version != command.request_version:
                raise IdentityFailure(409, "ACCESS_GRANT_VERSION_CHANGED", "访问授权版本已经变化")
            scope_ref = current.approved_scope_ref or current.definition.scope_ref
            if (
                scope_ref != command.scope_ref
                or current.definition.policy_ref != command.policy_ref
            ):
                raise IdentityFailure(
                    409, "ACCESS_GRANT_SCOPE_CHANGED", "变更范围或政策与原访问授权不一致"
                )
            if (
                current.status not in {GrantStatus.Approved, GrantStatus.Draft, GrantStatus.Pending}
                or (
                    operation == "disable" and (
                        current.status != GrantStatus.Approved
                        or current.enforcement_state != EnforcementState.ENABLED
                    )
                )
            ):
                raise IdentityFailure(
                    409, "ACCESS_WITHDRAW_STATE_CONFLICT", "当前状态不允许此访问授权操作"
                )
            now = datetime.now(UTC)
            retention = self.retention_policy(access, now)
            audit_event_id = uuid4()
            changes: dict[str, object] = {
                "version": str(int(current.version) + 1),
                "updated_at": now,
                "enforcement_state": EnforcementState.DISABLED,
                "effective": False,
            }
            if operation == "revoke":
                changes.update(
                    status=GrantStatus.Revoked, revocation_ref=audit_event_id,
                    revoked_by=context.executor_id, revoked_at=now,
                )
                if current.verification_state == VerificationState.Pending:
                    changes.update(
                        verification_state=VerificationState.NOT_RUN, verification_ref=None
                    )
            withdrawn = current.model_copy(update=changes)
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                withdrawn.model_dump(mode="json"),
            )
            self.store.append(
                connection, withdrawn, context.executor_id, operation, key, digest, now,
                current.version, reason=command.reason,
            )
            evidence: tuple[str, ...] = ()
            if current.policy_version is not None:
                receipt_id = self.store.append_pending_receipt(
                    connection, withdrawn, "DISABLE" if operation == "disable" else "REVOKE",
                    audit_event_id, now,
                )
                evidence = (f"access-grant-consumer-receipt:{receipt_id}",)
            self.append_audit(
                connection, access, withdrawn, operation, now, retention, evidence,
                event_id=audit_event_id,
            )
            return withdrawn

    def approve(
        self, access: SourceAccess, command: GrantDecisionInput, key: str
    ) -> AccessGrantView:
        if not 1 <= len(key) <= 128 or not key.strip():
            raise ValueError("访问授权决定标识无效")
        digest = parameter_digest(cast(dict[str, JsonValue], command.model_dump(mode="json")))
        with self.engine.begin() as connection:
            self.set_scope(connection, access)
            approver = self.authority.require_current(connection, access, "approve")
            previous = self.store.previous(
                connection,
                access.context.environment_id,
                access.context.organization_id,
                access.context.executor_id,
                "approve",
                key,
                digest,
            )
            if previous is not None:
                return self._read_authorized(connection, access, "approve", previous.grant_id)
            current = self.store.read(
                connection,
                access.context.environment_id,
                access.context.organization_id,
                command.grant_id,
                lock=True,
            )
            if current is None:
                raise IdentityFailure(404, "ACCESS_GRANT_UNAVAILABLE", "当前范围没有该访问授权")
            if current.version != command.request_version:
                raise IdentityFailure(409, "ACCESS_GRANT_VERSION_CHANGED", "访问授权版本已经变化")
            if (
                current.status != GrantStatus.Pending
                or current.definition.resource_revision != command.resource_revision
                or current.requested_by in {access.context.initiator_id, access.context.executor_id}
            ):
                raise IdentityFailure(403, "ACCESS_GRANT_DECISION_DENIED", "审批主体或申请状态无效")
            sources = self.authority.revalidate(
                connection, access, "approve", current.definition, current.requested_by
            )
            now = datetime.now(UTC)
            role_ids = {
                role_id
                for membership in approver.memberships
                if membership.environment_id == access.context.environment_id
                and membership.organization_id == access.context.organization_id
                and membership.valid_from <= now
                and (membership.valid_until is None or now < membership.valid_until)
                for role_id in (membership.role_ids or [])
            }
            rules = [
                rule
                for rule in sources.policy.separation.rules
                if rule.initiator_action == "access_grant.request"
                and rule.decision_action == "access_grant.approve"
                and rule.scope_ref == current.definition.scope_ref
                and (not rule.role_ids or bool(role_ids.intersection(rule.role_ids)))
            ]
            if len(rules) != 1:
                raise IdentityFailure(
                    409, "ACCESS_SEPARATION_UNCOVERED", "职责政策没有唯一适用规则"
                )
            rule = rules[0]
            if not rule.require_distinct_principals and rule.approved_compatibility_ref is None:
                raise IdentityFailure(403, "ACCESS_SEPARATION_DENIED", "职责政策缺少兼容批准依据")
            if command.decision == Decision.APPROVE:
                if (
                    command.scope_ref != current.definition.scope_ref
                    or command.expires_at is None
                    or not now < command.expires_at <= current.definition.expires_at
                ):
                    raise IdentityFailure(403, "ACCESS_GRANT_DECISION_DENIED", "批准范围或期限无效")
                status = "Approved"
                approved_scope = command.scope_ref
                approved_expiry = command.expires_at
                policy_version = sources.policy.role.policy_version
            else:
                if command.scope_ref is not None or command.expires_at is not None:
                    raise IdentityFailure(
                        409, "ACCESS_GRANT_DECISION_DENIED", "拒绝决定不能包含批准范围"
                    )
                status = "Rejected"
                approved_scope = None
                approved_expiry = None
                policy_version = None
            if sources.policy.role.policy_version is None:
                raise IdentityFailure(409, "ACCESS_ROLE_DENIED", "授权角色缺少当前政策版本")
            retention = self.retention_policy(access, now)
            decision_ref = uuid4()
            updated = AccessGrantView.model_validate(
                {
                    **current.model_dump(mode="json"),
                    "version": str(int(current.version) + 1),
                    "updated_at": now,
                    "status": status,
                    "decision_ref": decision_ref,
                    "decided_by": access.context.executor_id,
                    "decided_at": now,
                    "approved_scope_ref": approved_scope,
                    "approved_expires_at": approved_expiry,
                    "policy_version": policy_version,
                }
            )
            self.authority.directory.schemas.validate_reference(
                "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantView",
                updated.model_dump(mode="json"),
            )
            current_sources = self.authority.revalidate(
                connection, access, "approve", current.definition, current.requested_by
            )
            if current_sources != sources:
                raise IdentityFailure(409, "ACCESS_GRANT_SOURCE_CHANGED", "当前授权来源已经变化")
            final_now = datetime.now(UTC)
            if self.retention_policy(access, final_now) != retention:
                raise IdentityFailure(409, "AUDIT_POLICY_CHANGED", "当前审计保留政策已经变化")
            if approved_expiry is not None and approved_expiry <= final_now:
                raise IdentityFailure(409, "ACCESS_GRANT_DECISION_DENIED", "批准期限已经失效")
            self.store.append(
                connection,
                updated,
                access.context.executor_id,
                "approve",
                key,
                digest,
                now,
                current.version,
            )
            connection.execute(
                insert(self.store.decision).values(
                    environment_id=str(current.environment_id),
                    organization_id=str(current.organization_id),
                    decision_ref=decision_ref,
                    grant_id=current.grant_id,
                    result_version=int(updated.version),
                    decision=command.decision.value,
                    applicant_id=current.requested_by,
                    decider_id=access.context.executor_id,
                    scope_ref=current.definition.scope_ref,
                    approved_expires_at=approved_expiry,
                    role_id=sources.policy.role.resource_id,
                    role_policy_version=int(sources.policy.role.policy_version),
                    permission_ref=sources.policy.permission_set_revision,
                    permission_revision=int(sources.policy.permission_set_version),
                    permission_digest=sources.policy.permission_set_digest,
                    separation_ref=sources.policy.separation.policy_ref,
                    separation_version=int(sources.policy.separation.policy_version),
                    separation_digest=sources.policy.separation.policy_digest,
                    separation_rule_id=rule.rule_id,
                    reason=command.reason,
                    evidence_refs=[item.root for item in command.evidence_refs],
                    decided_at=now,
                )
            )
            self.append_audit(
                connection,
                access,
                updated,
                "approve",
                now,
                retention,
                tuple(item.root for item in command.evidence_refs),
            )
            return updated
