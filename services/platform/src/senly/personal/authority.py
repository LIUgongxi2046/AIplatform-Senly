from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import Kind
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.personal.sources import NotificationSource


class NotificationRecipientAuthority:
    def __init__(self, store: PostgresIdentityStore, identity: IdentityService) -> None:
        if identity.store is not store:
            raise ValueError("通知接收人与身份服务需要同一身份存储")
        self.store = store
        self.identity = identity

    def lock(
        self, connection: Connection, context: TrustedExecutionContext, receiver: UUID
    ) -> None:
        connection.execute(text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        ), {"environment": str(context.environment_id),
            "organization": str(context.organization_id)})
        for principal in sorted({context.initiator_id, context.executor_id, receiver}):
            connection.execute(text("SELECT identity.lock_principal(:environment,:principal)"), {
                "environment": context.environment_id, "principal": principal,
            }).scalar_one()

    def require(
        self, connection: Connection, context: TrustedExecutionContext, source: NotificationSource
    ) -> None:
        principal = connection.execute(select(self.store.principal).where(
            self.store.principal.c.environment_id == context.environment_id,
            self.store.principal.c.principal_id == source.receiver_id,
        )).mappings().one_or_none()
        if principal is None:
            raise IdentityFailure(403, "NOTIFICATION_RECEIVER_DENIED", "通知接收人不可用")
        record = self.store.read_identity_in_transaction(
            connection, principal["issuer"], principal["subject"], restricted_locks=True
        )
        if (
            record is None or not record.enabled or record.principal.kind != Kind.EMPLOYEE
            or record.principal.status != "Active"
            or record.principal.principal_id != source.receiver_id
        ):
            raise IdentityFailure(403, "NOTIFICATION_RECEIVER_DENIED", "通知接收人当前身份无效")
        resource = source.run_id if source.kind.value in {"RUN", "WAIT"} else source.resource_id
        if resource is None:
            raise ValueError("通知来源缺少原资源")
        self.identity.authorize_record(record, AccessRequest(
            environment_id=context.environment_id, organization_id=context.organization_id,
            resource_id=resource, action="run.read" if source.run_id is not None else "case.read",
            purpose=context.purpose,
        ), lambda issuer, subject: self.store.read_identity_in_transaction(
            connection, issuer, subject, restricted_locks=True
        ))
