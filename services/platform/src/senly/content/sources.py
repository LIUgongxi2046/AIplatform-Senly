from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from senly.identity.models import TrustedExecutionContext

from .errors import ContentFailure


def verify_source_authority(
    connection: Connection, context: TrustedExecutionContext, policy: RowMapping | dict[str, Any]
) -> None:
    if not connection.in_transaction():
        raise ValueError("来源核验需要调用方当前事务")
    values = {
        "environment": context.environment_id,
        "organization": context.organization_id,
        "source": policy["source_id"],
        "source_version": policy["source_version"],
        "acl_version": policy["acl_version"],
        "license": policy["license_ref"],
        "retention": policy["retention_policy_id"],
        "purpose": context.purpose,
    }
    current = connection.execute(
        text(
            "SELECT source_id FROM content.source_current WHERE environment_id=:environment "
            "AND organization_id=:organization AND source_id=:source "
            "AND source_version=:source_version "
            "AND acl_version=:acl_version AND active FOR SHARE"
        ),
        values,
    ).one_or_none()
    if current is None:
        raise ContentFailure(403, "SOURCE_VERSION_DENIED", "来源版本或当前ACL不可用")
    license_row = connection.execute(
        text(
            "SELECT license_ref FROM content.source_license WHERE environment_id=:environment "
            "AND organization_id=:organization AND license_ref=:license AND source_id=:source "
            "AND source_version=:source_version AND purpose=:purpose AND revoked_at IS NULL "
            "AND valid_from<=statement_timestamp() AND valid_until>statement_timestamp() FOR SHARE"
        ),
        values,
    ).one_or_none()
    retention = connection.execute(
        text(
            "SELECT retention_policy_id FROM content.retention_rule "
            "WHERE environment_id=:environment AND organization_id=:organization "
            "AND retention_policy_id=:retention AND purpose=:purpose AND revoked_at IS NULL "
            "AND valid_from<=statement_timestamp() AND valid_until>statement_timestamp() FOR SHARE"
        ),
        values,
    ).one_or_none()
    if license_row is None or retention is None:
        raise ContentFailure(403, "SOURCE_POLICY_DENIED", "来源许可或保留政策不可用")
    for principal in sorted({context.initiator_id, context.executor_id}):
        authorized = connection.execute(
            text(
                "SELECT principal_id FROM content.source_acl WHERE environment_id=:environment "
                "AND organization_id=:organization AND source_id=:source "
                "AND source_version=:source_version AND acl_version=:acl_version "
                "AND principal_id=:principal AND purpose=:purpose AND revoked_at IS NULL "
                "AND valid_from<=statement_timestamp() "
                "AND valid_until>statement_timestamp() FOR SHARE"
            ),
            {**values, "principal": principal},
        ).one_or_none()
        if authorized is None:
            raise ContentFailure(403, "SOURCE_ACL_DENIED", "当前主体没有来源用途授权")
