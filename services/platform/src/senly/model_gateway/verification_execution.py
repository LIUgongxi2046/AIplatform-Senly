from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import ModelVerificationInput
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.verification_assets import VerificationAssets
from senly.runtime.queue import JobLease, RuntimeQueue


def record_verification_execution(
    connection: Connection,
    queue: RuntimeQueue,
    context: TrustedExecutionContext,
    lease: JobLease,
    selection: ModelSelection,
    request: ModelVerificationInput,
    assets: VerificationAssets,
    policy_version: str,
    request_hash: str,
    *,
    verification_id: UUID | None = None,
    require_existing: bool = False,
) -> UUID:
    if not connection.in_transaction():
        raise ValueError("模型验证记录需要当前事务")
    if (
        context.action != "model.verify"
        or context.resource_id != selection.model_id
        or (context.environment_id, context.organization_id)
        != (lease.environment_id, lease.organization_id)
        or request.revision != selection.revision
        or assets.profile.capability != selection.capability
        or not policy_version.isdecimal()
        or int(policy_version) < 1
    ):
        raise PermissionError("模型验证运行依据不一致")
    queue.validate_current(connection, lease)
    values = {
        "environment": lease.environment_id,
        "organization": lease.organization_id,
        "run": lease.run_id,
        "step": lease.step_id,
        "job": lease.job_id,
        "model": selection.model_id,
        "revision": int(selection.revision),
        "manifest": selection.manifest_id,
        "node": selection.node_key,
        "capability": selection.capability,
        "profile": request.profile_ref,
        "input": request.input_ref,
        "scope": request.scope_ref,
        "budget": request.budget_scope_id,
        "initiator": context.initiator_id,
        "policy_version": int(policy_version),
        "profile_version": int(assets.profile_version),
        "input_version": int(assets.input_version),
        "profile_digest": assets.profile_checksum,
        "input_digest": assets.input_checksum,
        "request_hash": request_hash,
    }
    previous = (
        connection.execute(
            text(
                "SELECT * FROM model_gateway.verification_execution "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND run_id=:run AND step_id=:step"
            ),
            values,
        )
        .mappings()
        .one_or_none()
    )
    if previous is not None:
        expected = {
            "job_id": values["job"],
            "model_id": values["model"],
            "revision": values["revision"],
            "manifest_id": values["manifest"],
            "node_key": values["node"],
            "capability": values["capability"],
            "profile_ref": values["profile"],
            "input_ref": values["input"],
            "scope_ref": values["scope"],
            "budget_scope_id": values["budget"],
            "initiator_id": values["initiator"],
            "policy_version": values["policy_version"],
            "profile_version": values["profile_version"],
            "input_version": values["input_version"],
            "profile_digest": values["profile_digest"],
            "input_digest": values["input_digest"],
            "request_hash": values["request_hash"],
        }
        if any(previous[key] != value for key, value in expected.items()):
            raise ValueError("原模型验证运行已经固定其他依据")
        if verification_id is not None and previous["verification_id"] != verification_id:
            raise ValueError("原模型验证编号与执行记录不一致")
        return previous["verification_id"]
    if require_existing:
        raise ValueError("模型验证运行尚未登记")
    verification_id = verification_id or uuid4()
    connection.execute(
        text(
            "INSERT INTO model_gateway.verification_execution "
            "(environment_id,organization_id,verification_id,run_id,step_id,job_id,"
            "model_id,revision,manifest_id,node_key,capability,profile_ref,input_ref,"
            "scope_ref,budget_scope_id,initiator_id,policy_version,profile_version,input_version,"
            "profile_digest,input_digest,request_hash,created_at) VALUES "
            "(:environment,:organization,:verification,:run,:step,:job,:model,:revision,"
            ":manifest,:node,:capability,:profile,:input,:scope,:budget,:initiator,"
            ":policy_version,:profile_version,:input_version,:profile_digest,:input_digest,"
            ":request_hash,:created_at)"
        ),
        {**values, "verification": verification_id, "created_at": datetime.now(UTC)},
    )
    return verification_id
