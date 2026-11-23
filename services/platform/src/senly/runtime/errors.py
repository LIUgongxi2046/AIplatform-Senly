class VersionConflict(ValueError):
    pass


class IdempotencyConflict(ValueError):
    pass


class DebugContinuationEvidenceUnavailable(ValueError):
    pass


class DebugContinuationReceiptRequired(ValueError):
    pass


class CursorUnavailable(LookupError):
    pass


class CursorMismatch(ValueError):
    pass
