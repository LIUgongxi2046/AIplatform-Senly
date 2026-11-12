from senly.contracts.models import RecoveryAction


class IdentityFailure(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        recovery_action: RecoveryAction = RecoveryAction.REAUTHENTICATE,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.recovery_action = recovery_action
