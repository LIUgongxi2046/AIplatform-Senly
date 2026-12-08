from typing import cast
from uuid import UUID

from fastapi import APIRouter, FastAPI, Request
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.tool_models import ActionResult, ReceiptRef, Status1
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.models import TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.runtime.api import Authorize
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService

from .action_intents import ACTION_RESULT

READ_ACTION = text("""
    SELECT intent.version, intent.status,
           receipt.source_states[1] AS source_state,
           receipt.source_versions[1] AS source_version,
           receipt.receipt_refs,
           CASE WHEN intent.status = 'Unknown' THEN (
               SELECT job.job_id
               FROM runtime.result AS result
               JOIN runtime.job AS job
                 ON job.environment_id = result.environment_id
                AND job.organization_id = result.organization_id
                AND job.run_id = result.run_id
                AND job.step_id = intent.step_id
                AND job.job_id = CAST(result.content->>'reconciliation_job_id' AS uuid)
               WHERE result.environment_id = intent.environment_id
                 AND result.organization_id = intent.organization_id
                 AND result.run_id = intent.run_id
                 AND result.resource_type = 'action'
                 AND result.object_id = intent.action_id
                 AND result.schema_id = :schema_id
                 AND result.content->>'status' = 'Unknown'
           ) END AS reconciliation_job_id
    FROM integration.action_intent AS intent
    CROSS JOIN LATERAL (
        SELECT array_agg(source.source_event_id ORDER BY source.received_at DESC,
                         source.source_event_id) AS receipt_refs,
               array_agg(source.source_state ORDER BY source.received_at DESC,
                         source.source_event_id) AS source_states,
               array_agg(source.source_version ORDER BY source.received_at DESC,
                         source.source_event_id) AS source_versions
        FROM integration.action_receipt AS source
        WHERE source.environment_id = intent.environment_id
          AND source.organization_id = intent.organization_id
          AND source.action_id = intent.action_id
    ) AS receipt
    WHERE intent.environment_id = :environment_id
      AND intent.organization_id = :organization_id
      AND intent.action_id = :action_id
""")


def read_action(
    connection: Connection, context: TrustedExecutionContext, action_id: UUID,
) -> ActionResult:
    if (context.resource_id, context.action) != (action_id, "action.read"):
        raise PermissionError("当前身份没有原动作读取权限")
    return read_action_facts(connection, context, action_id)


def read_action_facts(
    connection: Connection, context: TrustedExecutionContext, action_id: UUID,
) -> ActionResult:
    record = connection.execute(READ_ACTION, {
        "environment_id": context.environment_id, "organization_id": context.organization_id,
        "action_id": action_id, "schema_id": ACTION_RESULT,
    }).mappings().one_or_none()
    if record is None:
        raise LookupError("当前范围没有对应动作")
    receipt_refs = cast(list[str] | None, record["receipt_refs"])
    return ActionResult(
        action_id=action_id, version=str(record["version"]), status=Status1(record["status"]),
        source_state=record["source_state"], source_version=record["source_version"],
        receipt_refs=[ReceiptRef(root=ref) for ref in receipt_refs or []],
        reconciliation_job_id=record["reconciliation_job_id"],
    )


def install_action_reads(
    application: FastAPI,
    runs: RunService,
    authorize: Authorize,
    identity: IdentityService,
    identity_store: PostgresIdentityStore,
) -> None:
    router = APIRouter(prefix="/api/v1")

    @router.get(
        "/actions/{id}", operation_id="getAction", openapi_extra={"x-permission": "action.read"}
    )
    def get_action(request: Request, id: UUID) -> ActionResult:
        context = authorize(request, id, "action.read")
        with runs.engine.begin() as connection:
            set_scope(
                connection, RunScope(context.environment_id, context.organization_id, UUID(int=0))
            )
            require_current_authorization(
                connection,
                identity_store,
                identity,
                context,
                id,
                "action.read",
                restricted_locks=True,
                authenticated_identity=trusted_request_identity(request),
            )
            result = read_action(connection, context, id)
            runs.results.registry.validate_reference(ACTION_RESULT, result.model_dump(mode="json"))
            return result

    application.include_router(router)
