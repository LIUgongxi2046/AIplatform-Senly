import re
from typing import Annotated

from fastapi import Header

from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure

QUOTED_VERSION_PATTERN = r'^"[1-9][0-9]*"$'
type VersionHeader = Annotated[str | None, Header(alias="If-Match", pattern=QUOTED_VERSION_PATTERN)]


def quoted_version(version: str | int) -> str:
    return f'"{version}"'


def require_version(if_match: VersionHeader = None) -> str:
    if if_match is None:
        raise IdentityFailure(
            428, "VERSION_REQUIRED", "需要当前 If-Match 版本", RecoveryAction.READ_CURRENT
        )
    if re.fullmatch(QUOTED_VERSION_PATTERN, if_match) is None:
        raise IdentityFailure(
            422, "VERSION_INVALID", "If-Match 版本格式无效", RecoveryAction.REVISE_INPUT
        )
    return if_match[1:-1]


def require_version_match(expected_version: str, current_version: str | int) -> None:
    if expected_version != str(current_version):
        raise IdentityFailure(
            409, "VERSION_CONFLICT", "资源版本已经更新", RecoveryAction.READ_CURRENT
        )
