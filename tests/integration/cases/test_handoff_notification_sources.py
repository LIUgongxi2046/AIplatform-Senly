from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import SecretStr
from senly.contracts.personal_models import NotificationCreateInput, NotificationEventType
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.personal.authority import NotificationRecipientAuthority
from senly.personal.notifications import NotificationService
from senly.personal.policies import SimulatedNotificationPolicyVerifier
from senly.personal.sources import case_handoff_sources
from senly.runtime.cursors import CursorCodec
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping

from tests.integration.cases.test_case_migration import case_database
from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment
from tests.integration.cases.test_handoff_create import body, handoff_environment
from tests.integration.cases.test_handoff_receipt import accept, receipt_environment
from tests.integration.cases.test_handoff_return import return_environment

__all__ = [
    "case_database", "case_read_environment", "handoff_environment", "receipt_environment",
    "return_environment",
]


def sources_for(
    engine: Engine, environment: CaseReadEnvironment, handoff_id: UUID, operation: str,
    action: str, resource_id: UUID,
):
    record = environment.identity.identity
    context: TrustedExecutionContext = environment.reader.authority.authorize_record(
        record,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=record.memberships[0].organization_id,
            resource_id=resource_id, action=action, purpose="SIMULATED-FR30",
        ),
        environment.reader.store.read_identity,
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )
        event = connection.execute(
            text(
                "SELECT event_id,case_id,case_version FROM cases.business_event "
                "WHERE handoff_id=:handoff AND event_type=:operation"
            ),
            {"handoff": handoff_id, "operation": operation},
        ).one()
        result = case_handoff_sources(connection, context, event.event_id)
        assert all(source.resource_id == event.case_id for source in result)
        assert all(source.resource_version == str(event.case_version) for source in result)
        return result


def test_create_handoff_notifies_only_actual_receiver(
    handoff_environment: CaseReadEnvironment, case_database: Engine,
) -> None:
    environment = handoff_environment
    response = environment.client.post(
        "/api/v1/handoffs", json=body(environment),
        headers={**environment.headers(), "Idempotency-Key": "SIMULATED-handoff-source-create"},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    sources = sources_for(
        case_database, environment, UUID(created["handoff_id"]), "createHandoff",
        "handoff.create", environment.identity.identity.memberships[0].organization_id,
    )
    assert len(sources) == 1
    assert str(sources[0].receiver_id) == created["receiver_id"]
    assert sources[0].event_type == NotificationEventType.HUMAN_REQUIRED


def test_accept_handoff_preserves_case_event_source(
    receipt_environment: CaseReadEnvironment, case_database: Engine,
) -> None:
    environment = receipt_environment
    response = accept(environment)
    assert response.status_code == 200, response.text
    sources = sources_for(
        case_database, environment, environment.handoff_id, "acceptHandoff",
        "handoff.accept", environment.handoff_id,
    )
    assert all(item.event_type == NotificationEventType.HANDOFF_RECEIVED for item in sources)


def test_return_handoff_preserves_case_event_source(
    return_environment: CaseReadEnvironment, case_database: Engine,
) -> None:
    environment = return_environment
    response = environment.client.post(
        f"/api/v1/handoffs/{environment.handoff_id}/return",
        json={"reason": "SIMULATED交接退回", "result_refs": ["urn:senly:simulation:return:1"]},
        headers={
            **environment.headers(), "Idempotency-Key": "SIMULATED-handoff-source-return",
            "If-Match": '"1"',
        },
    )
    assert response.status_code == 200, response.text
    sources = sources_for(
        case_database, environment, environment.handoff_id, "returnHandoff",
        "handoff.return", environment.handoff_id,
    )
    assert all(item.event_type == NotificationEventType.HANDOFF_RETURNED for item in sources)


def test_handoff_event_consumes_registered_policy_and_preserves_original_source(
    handoff_environment: CaseReadEnvironment, case_database: Engine,
) -> None:
    environment = handoff_environment
    original = environment.identity.identity
    organization = original.memberships[0].organization_id
    grants = tuple(
        original.grants[0].model_copy(update={
            "grant_id": uuid4(), "resource_id": organization, "action": action,
            "purpose": "SIMULATED-FR30",
        })
        for action in ("notification.create", "notification.consume")
    )
    record = original.model_copy(update={
        "grants": (*original.grants, *grants),
        "policy_version": str(int(original.policy_version) + 1),
    })
    environment.identity.store.put_identity(record)
    environment.identity.identity = record
    now = datetime.now(UTC)
    references = {kind: uuid4() for kind in ("ALLOWED_EVENT", "OVERDUE", "HANDOFF", "CHANNEL_EXCEPTION")}
    with case_database.begin() as connection:
        connection.execute(text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        ), {"environment": str(record.environment_id), "organization": str(organization)})
        for kind, policy_id in references.items():
            definition = (
                {"allowed_event_types": ["HUMAN_REQUIRED"]}
                if kind == "ALLOWED_EVENT" else {"enabled": kind == "HANDOFF"}
            )
            connection.execute(text(
                "INSERT INTO personal.notification_policy(environment_id,organization_id,"
                "policy_id,kind,version,definition,source_ref,valid_from,valid_until,"
                "created_by,created_at,environment_mode) VALUES (:environment,:organization,"
                ":policy,:kind,1,:definition,:source,:start,:end,:actor,:now,'SIMULATED')"
            ).bindparams(bindparam("definition", type_=JSONB)), {
                "environment": record.environment_id, "organization": organization,
                "policy": policy_id, "kind": kind, "definition": definition,
                "source": "urn:senly:simulation:notification-policy:" + kind,
                "start": now - timedelta(minutes=1), "end": now + timedelta(hours=1),
                "actor": record.principal.principal_id, "now": now,
            })

    def context_for(action: str, resource: UUID) -> TrustedExecutionContext:
        return environment.reader.authority.authorize_record(
            record,
            AccessRequest(
                environment_id=record.environment_id, organization_id=organization,
                resource_id=resource, action=action, purpose="SIMULATED-FR30",
            ),
            environment.reader.store.read_identity,
        )

    def revalidate(connection: Connection, context: TrustedExecutionContext) -> None:
        require_current_authorization(
            connection, environment.reader.store, environment.reader.authority,
            context, context.resource_id, context.action,
        )

    def source_revalidate(
        connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> None:
        source_context = context_for("case.read", row["source_resource_id"])
        require_current_authorization(
            connection, environment.reader.store, environment.reader.authority,
            source_context, source_context.resource_id, "case.read",
        )

    def resource_revalidate(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> None:
        current = context_for(action, resource)
        require_current_authorization(
            connection, environment.reader.store, environment.reader.authority,
            current, resource, action,
        )

    retention = SimulatedRetentionPolicySource((RetentionPolicy(
        environment_id=record.environment_id, organization_id=organization,
        retention_policy_id=uuid4(), source_ref="urn:senly:simulation:audit-retention",
        valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(hours=1),
    ),))
    service = NotificationService(
        case_database, AuditStore(environment.reader.schemas), retention,
        SimulatedNotificationPolicyVerifier(case_database), revalidate, source_revalidate,
        resource_revalidate,
        NotificationRecipientAuthority(environment.reader.store, environment.reader.authority),
        CursorCodec(SecretStr(str(uuid4())), 3600),
    )
    settings = NotificationCreateInput.model_validate({
        "kind": "NOTIFICATION_SETTINGS", "definition": {
            "enabled_event_types": ["HUMAN_REQUIRED"], "channels": ["WORKBENCH"],
            "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00", "timezone": "Asia/Shanghai"},
            "hide_body_when_locked": True, "public_device_presence_only": True,
            "allowed_event_policy_ref": references["ALLOWED_EVENT"],
            "overdue_policy_ref": references["OVERDUE"],
            "handoff_policy_ref": references["HANDOFF"],
            "channel_exception_policy_ref": references["CHANNEL_EXCEPTION"],
        },
    })
    saved = service.create_settings(context_for("notification.create", organization), settings, "case-settings")
    response = environment.client.post(
        "/api/v1/handoffs", json=body(environment),
        headers={**environment.headers(), "Idempotency-Key": "SIMULATED-handoff-consume"},
    )
    assert response.status_code == 201, response.text
    handoff_id = UUID(response.json()["handoff_id"])
    with case_database.connect() as connection:
        event = connection.execute(text(
            "SELECT event_id,case_id,case_version FROM cases.business_event "
            "WHERE handoff_id=:handoff AND event_type='createHandoff'"
        ), {"handoff": handoff_id}).one()
    context = context_for("notification.consume", organization)
    result = service.consume_event(context, "cases", event.event_id, record.principal.principal_id)
    assert service.consume_event(context, "cases", event.event_id, record.principal.principal_id) == result
    with case_database.connect() as connection:
        message = connection.execute(text(
            "SELECT source_kind,source_resource_id,source_version,settings_id,delivery_status "
            "FROM personal.notification_message WHERE notification_id=:notification"
        ), {"notification": result[0]}).one()
    assert message.source_kind == "CASE"
    assert message.source_resource_id == event.case_id
    assert message.source_version == event.case_version
    assert message.settings_id == saved.resource_id
    assert message.delivery_status == "Pending"
