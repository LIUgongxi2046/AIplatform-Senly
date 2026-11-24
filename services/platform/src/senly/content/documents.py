from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.asset_models import (
    AssetPackageFile,
    AssetPackageFileDescriptor,
    ContextProfileDefinition,
)
from senly.identity.models import TrustedExecutionContext

from .errors import ContentFailure
from .sources import verify_source_authority


def authorize_parse_document(
    connection: Connection,
    context: TrustedExecutionContext,
    document_id: UUID,
    document_version: int,
) -> None:
    if not connection.in_transaction():
        raise ValueError("解析文档授权需要调用方当前事务")
    if context.action != "application.run" or document_version < 1:
        raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有解析授权")
    values = {
        "environment": context.environment_id,
        "organization": context.organization_id,
        "document": document_id,
        "version": document_version,
        "initiator": context.initiator_id,
        "executor": context.executor_id,
        "purpose": context.purpose,
    }
    policy_id = connection.scalar(
        text(
            "SELECT u.policy_id FROM knowledge.document_version d "
            "JOIN content.promotion promotion ON promotion.environment_id=d.environment_id "
            "AND promotion.organization_id=d.organization_id "
            "AND promotion.document_id=d.doc_id AND promotion.object_id=d.original_object_ref "
            "JOIN content.upload_session u ON u.environment_id=promotion.environment_id "
            "AND u.organization_id=promotion.organization_id AND u.upload_id=promotion.upload_id "
            "WHERE d.environment_id=:environment AND d.organization_id=:organization "
            "AND d.doc_id=:document AND d.doc_version=:version"
        ),
        values,
    )
    if policy_id is None:
        raise ContentFailure(403, "CONTENT_DENIED", "解析文档没有可用来源")
    policy_lock = f"content-policy:{context.environment_id}:{context.organization_id}:{policy_id}"
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": policy_lock}
    )
    policy = (
        connection.execute(
            text(
                "SELECT p.* FROM knowledge.document_version d "
                "JOIN content.object_content o ON o.environment_id=d.environment_id "
                "AND o.organization_id=d.organization_id AND o.object_id=d.original_object_ref "
                "AND o.checksum=d.checksum "
                "JOIN content.promotion promotion ON promotion.environment_id=d.environment_id "
                "AND promotion.organization_id=d.organization_id "
                "AND promotion.document_id=d.doc_id AND promotion.object_id=o.object_id "
                "AND promotion.object_key=o.object_key AND promotion.status='Verified' "
                "JOIN content.upload_session u ON u.environment_id=promotion.environment_id "
                "AND u.organization_id=promotion.organization_id "
                "AND u.upload_id=promotion.upload_id "
                "JOIN content.source_policy p ON p.environment_id=u.environment_id "
                "AND p.organization_id=u.organization_id AND p.policy_id=u.policy_id "
                "AND p.version=u.policy_version "
                "WHERE d.environment_id=:environment AND d.organization_id=:organization "
                "AND d.doc_id=:document AND d.doc_version=:version "
                "AND d.status IN ('Submitted','Indexing','Published') "
                "AND u.principal_id IN (:initiator,:executor) "
                "AND u.purpose=:purpose AND p.purpose=:purpose "
                "AND p.source_id=d.source_id AND p.source_version=d.source_version "
                "AND p.license_ref=d.license_ref AND p.retention_policy_id=d.retention_policy_id "
                "AND p.acl_version=d.acl_version AND p.revoked_at IS NULL "
                "AND p.valid_from<=statement_timestamp() AND p.valid_until>statement_timestamp() "
                "AND NOT EXISTS(SELECT 1 FROM content.source_policy newer "
                "WHERE newer.environment_id=p.environment_id "
                "AND newer.organization_id=p.organization_id AND newer.policy_id=p.policy_id "
                "AND newer.version>p.version) FOR SHARE OF d"
            ),
            values,
        )
        .mappings()
        .one_or_none()
    )
    if policy is None:
        raise ContentFailure(403, "CONTENT_DENIED", "解析文档或来源政策不可用")
    verify_source_authority(connection, context, policy)


def verify_skill_document(
    connection: Connection, context: TrustedExecutionContext,
    profile: ContextProfileDefinition, file: AssetPackageFileDescriptor | AssetPackageFile,
) -> None:
    if not connection.in_transaction():
        raise ValueError("Skill 原件核验需要调用方当前事务")
    versions = [
        item.version for item in profile.resource_versions if item.resource_id == file.resource_id
    ]
    if (
        (context.resource_id, context.action) != (file.resource_id, "asset_content.read")
        or context.purpose != profile.purpose
        or versions != [file.resource_version]
    ):
        raise ContentFailure(403, "SKILL_ORIGINAL_SCOPE_DENIED", "原件超出已登记的上下文范围")
    policy_lock = (
        f"content-policy:{context.environment_id}:{context.organization_id}:"
        f"{profile.source_use_policy_ref}"
    )
    connection.execute(
        text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key,0))"), {"key": policy_lock},
    )
    policy = connection.execute(text("""
        SELECT * FROM content.lock_skill_original(
            :environment, :organization, :document, :version, :policy, :license,
            :retention, :purpose, :checksum, :media_type, :size
        )
    """), {
        "environment": context.environment_id,
        "organization": context.organization_id,
        "document": file.resource_id,
        "version": int(file.resource_version),
        "policy": profile.source_use_policy_ref,
        "license": file.license_ref,
        "retention": profile.retention_policy_id,
        "purpose": context.purpose,
        "checksum": file.checksum,
        "media_type": file.media_type,
        "size": int(file.byte_length),
    }).mappings().one_or_none()
    if policy is None:
        raise ContentFailure(403, "SKILL_ORIGINAL_UNAVAILABLE", "原件、摘要或来源政策未通过核验")
    verify_source_authority(connection, context, policy)
