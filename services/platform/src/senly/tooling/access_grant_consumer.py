from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import insert, text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import AccessGrantView
from senly.contracts.core_models import Kind
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.tooling.access_grant_authority import SourceAccess
from senly.tooling.access_grants import AccessGrantService


@dataclass(frozen=True)
class AppliedApiAccess:
    grant_id: UUID
    grant_version: str
    receipt_id: UUID

    def references(self) -> dict[str, str]:
        return {
            "grant_id": str(self.grant_id),
            "grant_version": self.grant_version,
            "receipt_id": str(self.receipt_id),
        }


class AccessGrantConsumer:
    def __init__(self, grants: AccessGrantService) -> None:
        self.grants = grants

    def run_once(self, access: SourceAccess) -> bool:
        grants = self.grants
        context = access.context
        with grants.engine.begin() as connection:
            grants.set_scope(connection, access)
            identity = grants.authority.require_current(connection, access, "consume")
            if identity.principal.kind != Kind.SERVICE or access.identity.transport != "BEARER":
                raise IdentityFailure(403, "ACCESS_CONSUMER_DENIED", "应用授权需要登记的服务身份")
            event_id = connection.scalar(text(
                "SELECT o.event_id FROM runtime.outbox o "
                "JOIN tooling.access_grant_record r ON r.environment_id=o.environment_id::text "
                "AND r.organization_id=o.organization_id::text AND r.grant_id=o.aggregate_id "
                "AND r.version=o.aggregate_version "
                "JOIN identity.managed_resource i ON i.environment_id=o.environment_id "
                "AND i.organization_id=o.organization_id AND i.resource_id=r.consumer_id "
                "AND i.resource_kind='service-identities' "
                "JOIN LATERAL ("
                "SELECT c.state FROM tooling.access_grant_consumer_receipt c "
                "WHERE (c.environment_id,c.organization_id,c.grant_id,c.consumer_id)="
                "(r.environment_id,r.organization_id,r.grant_id,r.consumer_id) "
                "AND c.policy_version=(r.payload->>'policy_version')::bigint "
                "ORDER BY c.receipt_version DESC LIMIT 1"
                ") receipt ON receipt.state='Pending' "
                "WHERE o.environment_id=:environment AND o.organization_id=:organization "
                "AND o.event_type IN ('access_grant.enable','access_grant.disable',"
                "'access_grant.revoke') "
                "AND r.consumer_kind='SERVICE' AND i.payload->>'principal_id'=:principal "
                "AND r.payload#>>'{definition,purpose}'=:purpose "
                "ORDER BY o.created_at,o.event_id LIMIT 1"
            ), {
                "environment": context.environment_id, "organization": context.organization_id,
                "principal": str(context.executor_id), "purpose": context.purpose,
            })
        return event_id is not None and self.reconcile_event(access, event_id)

    def reconcile_event(self, access: SourceAccess, event_id: UUID) -> bool:
        grants = self.grants
        context = access.context
        with grants.engine.begin() as connection:
            grants.set_scope(connection, access)
            identity = grants.authority.require_current(connection, access, "consume")
            if identity.principal.kind != Kind.SERVICE or access.identity.transport != "BEARER":
                raise IdentityFailure(403, "ACCESS_CONSUMER_DENIED", "应用授权需要登记的服务身份")
            grant_id = connection.scalar(text(
                "SELECT aggregate_id FROM runtime.outbox "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND event_id=:event AND event_type IN "
                "('access_grant.enable','access_grant.disable','access_grant.revoke')"
            ), {
                "environment": context.environment_id, "organization": context.organization_id,
                "event": event_id,
            })
            if grant_id is None:
                raise IdentityFailure(
                    404, "ACCESS_CHANGE_EVENT_UNAVAILABLE", "当前范围没有授权变更"
                )
            view = grants.store.read(
                connection, context.environment_id, context.organization_id, grant_id, lock=True
            )
            if view is None or view.definition.consumer.kind.value != "SERVICE":
                raise IdentityFailure(403, "ACCESS_CONSUMER_DENIED", "当前授权与服务身份不匹配")
            definition = view.definition
            registered = grants.authority.consumers.read(
                connection, context, access.identity, definition.consumer.consumer_id,
                definition.purpose, definition.valid_from, definition.expires_at,
            )
            if registered.principal_id != context.executor_id:
                raise IdentityFailure(403, "ACCESS_CONSUMER_DENIED", "当前服务不是登记的消费方")
            receipt = grants.store.latest_receipt(connection, view)
            if receipt is None or receipt["state"] != "Pending":
                return False
            if receipt["object_version"] != int(view.version):
                raise IdentityFailure(409, "ACCESS_RECEIPT_CHANGED", "待处理回执与授权修订不一致")
            if receipt["operation"] == "ENABLE":
                self.require_enable_sources(connection, access, view)
            now = datetime.now(UTC)
            audit_event_id = uuid4()
            verification = (
                view.verification_ref if receipt["operation"] == "ENABLE" else audit_event_id
            )
            connection.execute(insert(grants.store.consumer_receipt).values(
                **grants.store.receipt_scope(view), receipt_id=uuid4(),
                receipt_version=receipt["receipt_version"] + 1,
                supersedes_receipt_id=receipt["receipt_id"], operation=receipt["operation"],
                state="Applied", verification_ref=verification, audit_event_id=audit_event_id,
                enforced_at=now, created_at=now,
            ))
            grants.append_audit(
                connection, access, view, "consumer_applied", now,
                grants.retention_policy(access, now),
                (f"access-grant-consumer-receipt:{receipt['receipt_id']}", f"outbox:{event_id}"),
                event_id=audit_event_id,
            )
            return True

    def require_enable_sources(
        self, connection: Connection, access: SourceAccess, view: AccessGrantView
    ) -> None:
        grants = self.grants
        sources = grants.authority.revalidate(
            connection, access, "consume", view.definition, view.requested_by
        )
        row = connection.execute(text(
            "SELECT profile_ref,profile_version,profile_digest,expires_at "
            "FROM tooling.access_grant_verification WHERE environment_id=:environment "
            "AND organization_id=:organization AND grant_id=:grant AND verification_ref=:proof"
        ), {
            "environment": str(view.environment_id), "organization": str(view.organization_id),
            "grant": view.grant_id, "proof": view.verification_ref,
        }).mappings().one_or_none()
        if (
            row is None
            or view.policy_version is None
            or sources.policy.role.policy_version != view.policy_version.root
            or sources.consumer_principal_id != access.context.executor_id
            or not sources.target.available
            or view.approved_expires_at is None
            or not view.definition.valid_from <= datetime.now(UTC) < view.approved_expires_at
            or row["expires_at"] <= datetime.now(UTC)
        ):
            raise IdentityFailure(403, "ACCESS_GRANT_NOT_EFFECTIVE", "当前授权依据已经失效")
        profile = grants.authority.read_verification_profile(
            connection, access, view.definition, row["profile_ref"], operation="consume"
        )
        if (
            profile.revision.revision != str(row["profile_version"])
            or profile.content.checksum != row["profile_digest"]
        ):
            raise IdentityFailure(403, "ACCESS_GRANT_NOT_EFFECTIVE", "当前核查配置已经变化")

    def authorize_api_read(
        self,
        connection: Connection,
        identity: AuthenticatedIdentity,
        context: TrustedExecutionContext,
        resource_id: UUID,
        revision: int,
    ) -> AppliedApiAccess | None:
        grants = self.grants
        directory = grants.authority.directory
        store = directory.store
        authority = directory.authority
        require_current_authorization(
            connection, store, authority, context, context.resource_id, context.action,
            restricted_locks=True, authenticated_identity=identity,
        )
        record = authority.validate_current(
            identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        if record.principal.kind == Kind.EMPLOYEE:
            return None
        if identity.transport != "BEARER" or record.principal.kind != Kind.SERVICE:
            raise IdentityFailure(403, "ACCESS_CONSUMER_DENIED", "当前身份无法消费接口授权")
        matching = connection.scalars(text(
            "SELECT r.payload FROM tooling.access_grant_record r "
            "JOIN identity.managed_resource i ON i.environment_id=r.environment_id::uuid "
            "AND i.organization_id=r.organization_id::uuid AND i.resource_id=r.consumer_id "
            "AND i.resource_kind='service-identities' "
            "WHERE r.environment_id=:environment AND r.organization_id=:organization "
            "AND r.consumer_kind='SERVICE' AND i.payload->>'principal_id'=:principal "
            "AND r.resource_kind='API' AND r.resource_id=:resource "
            "AND r.resource_revision=:revision AND r.status='Approved' "
            "AND r.enforcement_state='ENABLED' "
            "AND r.payload#>>'{definition,purpose}'=:purpose "
            "AND jsonb_exists(r.payload#>'{definition,actions}', 'api.read') "
            "ORDER BY r.version DESC, r.grant_id FOR SHARE OF r"
        ), {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
            "principal": str(context.executor_id), "resource": resource_id, "revision": revision,
            "purpose": context.purpose,
        }).all()
        now = datetime.now(UTC)
        current: list[tuple[AccessGrantView, UUID]] = []
        for payload in matching:
            view = AccessGrantView.model_validate(payload)
            receipt = grants.store.applied_enable_receipt(connection, view, now)
            if receipt is not None:
                current.append((view, receipt["receipt_id"]))
        if len(current) != 1:
            raise IdentityFailure(403, "ACCESS_GRANT_NOT_EFFECTIVE", "缺少唯一生效的接口访问授权")
        consumer_context = authority.authorize_record(
            record, AccessRequest(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=context.organization_id, action="access_grant.consume",
                purpose=context.purpose, delegation_id=context.delegation_id,
            ),
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
        )
        view, receipt_id = current[0]
        consumer_access = SourceAccess(consumer_context, identity, None)
        self.require_enable_sources(connection, consumer_access, view)
        return AppliedApiAccess(view.grant_id, view.version, receipt_id)
