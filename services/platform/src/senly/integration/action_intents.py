from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.tool_models import Status1
from senly.runtime.admission import ActionPublication
from senly.runtime.results import RunScope

ACTION_RESULT = "urn:senly:lld:tools:1.0.0#/$defs/ActionResult"


def record_dispatch(
    connection: Connection,
    scope: RunScope,
    publication: ActionPublication,
    *,
    step_id: UUID,
    action_id: UUID,
    business_key: str,
    parameter_hash: str,
    approval_ref: UUID,
    source_request_id: str,
) -> None:
    connection.execute(
        text(
            "INSERT INTO integration.action_intent(environment_id,organization_id,action_id,"
            "source_system_id,business_key,run_id,step_id,definition_version,parameter_hash,"
            "approval_ref,source_request_id,status) VALUES(:environment_id,:organization_id,"
            ":action_id,:source_system_id,:business_key,:run_id,:step_id,:definition_version,"
            ":parameter_hash,:approval_ref,:source_request_id,'Dispatching')"
        ),
        {
            **scope.parameters(),
            "action_id": action_id,
            "source_system_id": publication.source_system_id,
            "business_key": business_key,
            "step_id": step_id,
            "definition_version": publication.definition_version,
            "parameter_hash": parameter_hash,
            "approval_ref": approval_ref,
            "source_request_id": source_request_id,
        },
    )


def record_source_outcome(
    connection: Connection,
    environment_id: UUID,
    organization_id: UUID,
    action_id: UUID,
    status: Status1,
) -> None:
    connection.execute(
        text(
            "UPDATE integration.action_intent SET status=:status,version=version+1 "
            "WHERE environment_id=:environment_id AND organization_id=:organization_id "
            "AND action_id=:action_id AND status<>:status AND (status='Dispatching' "
            "OR (status='Unknown' AND :status IN ('Accepted','Verified')) "
            "OR (status='Accepted' AND :status='Verified'))"
        ),
        {
            "environment_id": environment_id,
            "organization_id": organization_id,
            "action_id": action_id,
            "status": status.value,
        },
    )


def record_source_receipt(
    connection: Connection,
    environment_id: UUID,
    organization_id: UUID,
    action_id: UUID,
    *,
    source_event_id: str,
    source_version: str,
    source_state: str,
    received_at: datetime,
    payload_ref: UUID,
) -> None:
    connection.execute(
        text(
            "INSERT INTO integration.action_receipt(environment_id,organization_id,action_id,"
            "source_event_id,source_version,source_state,received_at,payload_ref) "
            "SELECT environment_id,organization_id,action_id,:source_event_id,:source_version,"
            ":source_state,:received_at,:payload_ref FROM integration.action_intent "
            "WHERE environment_id=:environment_id "
            "AND organization_id=:organization_id AND action_id=:action_id"
        ),
        {
            "environment_id": environment_id,
            "organization_id": organization_id,
            "action_id": action_id,
            "source_event_id": source_event_id,
            "source_version": source_version,
            "source_state": source_state,
            "received_at": received_at,
            "payload_ref": payload_ref,
        },
    )
