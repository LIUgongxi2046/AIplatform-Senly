class ModelInputError(ValueError):
    status_code = 422
    code = "INVALID_MODEL_INPUT"


class ModelVersionConflict(ModelInputError):
    status_code = 409
    code = "MODEL_VERSION_CONFLICT"


class ModelCommandConflict(ModelInputError):
    status_code = 409
    code = "IDEMPOTENCY_CONFLICT"


class ModelUnavailable(ModelInputError):
    status_code = 404
    code = "MODEL_UNAVAILABLE"


class ModelVersionRequired(ModelInputError):
    status_code = 428
    code = "MODEL_VERSION_REQUIRED"


class ModelScopeVersionConflict(ModelInputError):
    status_code = 409
    code = "SCOPE_VERSION_CONFLICT"


class ModelSendUnknown(RuntimeError):
    status_code = 503

    def __init__(self, message: str, call_id: object) -> None:
        super().__init__(message)
        self.call_id = call_id
