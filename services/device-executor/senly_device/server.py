import os
import socket
from pathlib import Path

import uvicorn
from fastapi import FastAPI


def create_listener(socket_path: Path) -> socket.socket:
    if socket_path.parent.stat().st_uid != os.getuid():
        raise PermissionError("本地服务目录所有者无效")
    socket_path.parent.chmod(0o700)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(socket_path))
    socket_path.chmod(0o600)
    listener.listen(128)
    return listener


def serve(application: FastAPI, socket_path: Path) -> None:
    listener = create_listener(socket_path)
    server = uvicorn.Server(uvicorn.Config(application, access_log=False, log_level="error"))
    try:
        server.run(sockets=[listener])
    finally:
        listener.close()
        socket_path.unlink()
