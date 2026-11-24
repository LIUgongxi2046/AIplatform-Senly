import hashlib
from base64 import b64decode

from sqlalchemy.engine import Connection

from senly.content.documents import verify_skill_document
from senly.contracts.asset_models import (
    AssetPackageFile,
    AssetPackageFileDescriptor,
    ContextProfileDefinition,
    Encoding,
    SkillDefinition,
)
from senly.identity.models import TrustedExecutionContext

from .errors import AssetFailure
from .revisions import AssetService, require_authority


def authorize_external_skill_file(
    assets: AssetService, connection: Connection, context: TrustedExecutionContext,
    definition: SkillDefinition, profile: ContextProfileDefinition,
    file: AssetPackageFileDescriptor | AssetPackageFile,
) -> None:
    if file.resource_id not in definition.supporting_files or definition.purpose != context.purpose:
        raise PermissionError("文件缺少 Skill 发布的资料引用或用途授权")
    current = assets.authorize(connection, context, file.resource_id, "asset_content.read")
    require_authority(current, file.resource_id, "asset_content.read")
    if (
        current.environment_id, current.organization_id, current.initiator_id,
        current.executor_id, current.purpose,
    ) != (
        context.environment_id, context.organization_id, context.initiator_id,
        context.executor_id, context.purpose,
    ):
        raise PermissionError("文件授权与原 Skill 的组织、主体或用途不一致")
    verify_skill_document(connection, current, profile, file)


def verify_skill_file_contents(file: AssetPackageFile) -> None:
    content = (
        file.content.encode() if file.encoding is Encoding.UTF8
        else b64decode(file.content, validate=True)
    )
    if (
        len(content) != int(file.byte_length)
        or hashlib.sha256(content).hexdigest() != file.checksum
    ):
        raise AssetFailure(422, "SKILL_FILE_DIGEST_INVALID", "Skill 文件正文与固定摘要不一致")
