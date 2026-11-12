import json
import os
import sys

import httpx2 as httpx
import nativemessaging  # pyright: ignore[reportMissingTypeStubs]


def run(socket_path: str, allowed_origins: frozenset[str]) -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in allowed_origins:
        raise PermissionError("Native Messaging来源未登记")
    transport = httpx.HTTPTransport(uds=socket_path, retries=0)
    with httpx.Client(transport=transport, base_url="http://localhost", timeout=5) as client:
        message = json.loads(nativemessaging.get_message_raw())
        response = client.post("/native", json=message, headers={"X-Native-Origin": sys.argv[1]})
        response.raise_for_status()
        nativemessaging.send_message_raw(json.dumps(response.json()))


if __name__ == "__main__":
    run(
        os.environ["SENLY_NATIVE_SOCKET"], frozenset(json.loads(os.environ["SENLY_NATIVE_ORIGINS"]))
    )
