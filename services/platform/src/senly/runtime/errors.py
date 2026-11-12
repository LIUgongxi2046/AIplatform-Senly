class VersionConflict(ValueError):
    pass


class IdempotencyConflict(ValueError):
    pass


class CursorUnavailable(LookupError):
    pass


class CursorMismatch(ValueError):
    pass
