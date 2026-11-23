import argparse
import fcntl
import os
import selectors
import signal
import subprocess
import sys
from pathlib import Path
from types import FrameType
from typing import NoReturn


def stop(signum: int, frame: FrameType | None) -> NoReturn:
    raise SystemExit(128 + signum)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    arguments = parser.parse_args()
    directory = arguments.directory.resolve(strict=True)
    lock_path = directory.with_name(directory.name + ".lock")
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with os.fdopen(descriptor, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker = subprocess.Popen(
            [
                str(arguments.server),
                "--directory",
                str(directory),
                "--address",
                "127.0.0.1",
                "--port",
                str(arguments.port),
                "--silent",
                "--no-vhost-buckets",
            ],
            stdin=subprocess.DEVNULL,
            pass_fds=(lock.fileno(),),
        )
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(sys.stdin, selectors.EVENT_READ)
                while worker.poll() is None:
                    if selector.select(timeout=0.1):
                        if os.read(sys.stdin.fileno(), 1):
                            raise ValueError("对象服务父进程管道仅用于生命周期控制")
                        return
                raise SystemExit(worker.returncode)
        finally:
            if worker.poll() is None:
                worker.terminate()
            worker.wait(timeout=10)


if __name__ == "__main__":
    main()
