from typing import NoReturn

from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure


def reject(status: int, code: str, message: str) -> NoReturn:
    action = RecoveryAction.REVISE_INPUT if status == 422 else RecoveryAction.READ_CURRENT
    raise IdentityFailure(status, code, message, action)
