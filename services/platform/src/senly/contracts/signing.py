import hashlib

import rfc8785
from pydantic import JsonValue


def parameter_digest(parameters: dict[str, JsonValue]) -> str:
    return hashlib.sha256(rfc8785.dumps(parameters)).hexdigest()
