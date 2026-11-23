from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import MetaData, Table, insert
from sqlalchemy.engine import Connection, Engine

from senly.contracts.case_models import HandoffView, WorkItemView
from senly.identity.models import TrustedExecutionContext


class CaseNotifications:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        metadata = MetaData(schema="cases")
        self.events = Table("business_event", metadata, autoload_with=engine)
        self.notifications = Table("notification_outbox", metadata, autoload_with=engine)

    def enqueue_case(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        case_id: UUID,
        case_version: int,
        recipients: set[UUID],
        event_id: UUID,
        event_type: str,
        occurred_at: datetime,
        source_ref: str | None = None,
        source_event_key: str | None = None,
    ) -> None:
        if connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError("事项通知必须使用原业务事务及数据库连接")
        if not recipients:
            raise ValueError("事项通知需要至少一名接收人")
        moment = occurred_at
        source_ref = source_ref or (
            "urn:senly:cases:case:" + str(case_id) + ":version:" + str(case_version)
        )
        connection.execute(
            insert(self.events).values(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                case_id=case_id,
                event_id=event_id,
                version=1,
                created_at=moment,
                created_by=context.executor_id,
                updated_at=moment,
                source_ref=source_ref,
                source_event_key=source_event_key
                or event_type + ":" + str(case_id) + ":" + str(case_version),
                event_type=event_type,
                case_version=case_version,
                evidence_refs=["urn:senly:audit:event:" + str(event_id)],
            )
        )
        connection.execute(
            insert(self.notifications),
            [
                {
                    "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "case_id": case_id,
                    "notification_id": uuid4(),
                    "version": 1,
                    "created_at": moment,
                    "created_by": context.executor_id,
                    "updated_at": moment,
                    "event_id": event_id,
                    "recipient_id": recipient_id,
                    "purpose": context.purpose,
                    "status": "Pending",
                    "delivery_run_id": None,
                    "delivery_ref": None,
                    "receipt_ref": None,
                }
                for recipient_id in sorted(recipients)
            ],
        )

    def enqueue_work_item(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        work_item: WorkItemView,
        case_version: int,
        case_owner_id: UUID,
        event_id: UUID,
        operation: Literal["createWorkItem", "acceptWorkItem", "returnWorkItem"],
    ) -> None:
        if connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError("事项通知必须使用原业务事务及数据库连接")
        action = {
            "createWorkItem": "work_item.create",
            "acceptWorkItem": "work_item.accept",
            "returnWorkItem": "work_item.return",
        }[operation]
        resource_id = (
            context.organization_id if operation == "createWorkItem" else work_item.work_item_id
        )
        if (
            context.environment_id,
            context.organization_id,
            context.resource_id,
            context.action,
        ) != (
            work_item.environment_id,
            work_item.organization_id,
            resource_id,
            action,
        ):
            raise PermissionError("事项通知与当前业务授权范围不一致")
        common = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
            "case_id": work_item.case_id,
            "version": 1,
            "created_at": work_item.updated_at,
            "created_by": context.executor_id,
            "updated_at": work_item.updated_at,
        }
        connection.execute(
            insert(self.events).values(
                **common,
                event_id=event_id,
                source_ref="urn:senly:cases:work-item:"
                + str(work_item.work_item_id)
                + ":version:"
                + work_item.version,
                source_event_key=operation
                + ":"
                + str(work_item.work_item_id)
                + ":"
                + work_item.version,
                event_type=operation,
                case_version=case_version,
                evidence_refs=["urn:senly:audit:event:" + str(event_id)],
            )
        )
        recipients = {work_item.owner_id, work_item.created_by, case_owner_id}
        connection.execute(
            insert(self.notifications),
            [
                {
                    **common,
                    "notification_id": uuid4(),
                    "event_id": event_id,
                    "recipient_id": recipient_id,
                    "purpose": context.purpose,
                    "status": "Pending",
                    "delivery_run_id": None,
                    "delivery_ref": None,
                    "receipt_ref": None,
                }
                for recipient_id in sorted(recipients)
            ],
        )

    def enqueue_handoff(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        handoff: HandoffView,
        case_version: int,
        case_owner_id: UUID,
        event_id: UUID,
        operation: Literal["createHandoff", "acceptHandoff", "returnHandoff"],
    ) -> None:
        if connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError("事项通知必须使用原业务事务及数据库连接")
        action = {
            "createHandoff": "handoff.create",
            "acceptHandoff": "handoff.accept",
            "returnHandoff": "handoff.return",
        }[operation]
        resource_id = (
            context.organization_id if operation == "createHandoff" else handoff.handoff_id
        )
        if (
            context.environment_id,
            context.organization_id,
            context.resource_id,
            context.action,
        ) != (
            handoff.environment_id,
            handoff.organization_id,
            resource_id,
            action,
        ):
            raise PermissionError("事项通知与当前业务授权范围不一致")
        common = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
            "case_id": handoff.case_id,
            "version": 1,
            "created_at": handoff.updated_at,
            "created_by": context.executor_id,
            "updated_at": handoff.updated_at,
        }
        connection.execute(
            insert(self.events).values(
                **common,
                event_id=event_id,
                source_ref="urn:senly:cases:handoff:"
                + str(handoff.handoff_id)
                + ":version:"
                + handoff.version,
                source_event_key=operation
                + ":"
                + str(handoff.handoff_id)
                + ":"
                + handoff.version,
                event_type=operation,
                case_version=case_version,
                handoff_id=handoff.handoff_id,
                evidence_refs=["urn:senly:audit:event:" + str(event_id)],
            )
        )
        recipients = {handoff.receiver_id, handoff.created_by, case_owner_id}
        connection.execute(
            insert(self.notifications),
            [
                {
                    **common,
                    "notification_id": uuid4(),
                    "event_id": event_id,
                    "recipient_id": recipient_id,
                    "purpose": context.purpose,
                    "status": "Pending",
                    "delivery_run_id": None,
                    "delivery_ref": None,
                    "receipt_ref": None,
                }
                for recipient_id in sorted(recipients)
            ],
        )
