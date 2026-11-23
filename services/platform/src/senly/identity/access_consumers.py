from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import Kind
from senly.contracts.identity_models import IdentityLifecycle, ServiceIdentityView
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext


class ServiceConsumerSource:
    def __init__(self, directory: IdentityDirectory) -> None:
        self.directory = directory

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        consumer_id: UUID,
        purpose: str,
        valid_from: datetime,
        expires_at: datetime,
    ) -> ServiceIdentityView:
        if not connection.in_transaction():
            raise ValueError("服务消费者核验需要调用方当前事务")
        expected = self.directory.store.engine.url
        actual = connection.engine.url
        if (actual.drivername, actual.host, actual.port, actual.database, actual.query) != (
            expected.drivername,
            expected.host,
            expected.port,
            expected.database,
            expected.query,
        ):
            raise ValueError("服务消费者与身份授权需要同一数据库")
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与执行主体不一致")
        store = self.directory.store
        authority = self.directory.authority
        current = authority.validate_current(
            identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        read_context = authority.authorize_record(
            current,
            AccessRequest(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=consumer_id,
                action="service_identity.read",
                purpose=context.purpose,
                delegation_id=context.delegation_id,
            ),
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
        )
        require_current_authorization(
            connection,
            store,
            authority,
            read_context,
            consumer_id,
            "service_identity.read",
            restricted_locks=True,
            authenticated_identity=identity,
        )
        connection.execute(
            text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "kind": "service-identities",
            },
        )
        require_current_authorization(
            connection,
            store,
            authority,
            read_context,
            consumer_id,
            "service_identity.read",
            restricted_locks=True,
            authenticated_identity=identity,
        )
        table = self.directory.resource
        payload = connection.scalar(
            select(table.c.payload).where(
                table.c.environment_id == context.environment_id,
                table.c.organization_id == context.organization_id,
                table.c.resource_kind == "service-identities",
                table.c.resource_id == consumer_id,
            )
        )
        if payload is None:
            raise IdentityFailure(404, "SERVICE_CONSUMER_UNAVAILABLE", "当前范围没有该服务身份")
        service = ServiceIdentityView.model_validate(payload)
        principal = store.read_principal_in_transaction(
            connection, context.environment_id, service.principal_id, restricted_locks=True
        )
        owner = None if principal is None else principal.service_ownership
        definition = service.definition
        now = datetime.now(UTC)
        if (
            service.status != IdentityLifecycle.Active
            or principal is None
            or not principal.enabled
            or principal.principal.kind != Kind.SERVICE
            or principal.principal.status != "Active"
            or principal.subject != definition.external_subject
            or principal.authentication_version != service.authentication_version
            or set(principal.allowed_client_ids)
            != {item.root for item in definition.allowed_client_ids}
            or owner is None
            or owner.organization_id != context.organization_id
            or owner.purpose != purpose
            or definition.purpose != purpose
            or owner.department_id != definition.department_id
            or owner.responsible_employee_id != definition.responsible_employee_id
            or owner.cost_center_id != definition.cost_center_id
            or owner.budget_scope_id != definition.budget_scope_id
            or owner.approval_ref != definition.approval_ref
            or owner.valid_from != definition.valid_from
            or owner.valid_until != definition.valid_until
            or not owner.valid_from <= now < owner.valid_until
            or not owner.valid_from <= valid_from < expires_at <= owner.valid_until
        ):
            raise IdentityFailure(403, "SERVICE_CONSUMER_DENIED", "服务身份或责任范围无效")
        return service
