import hashlib
import resource
import sys


def main() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    payload = sys.stdin.buffer.read(1024 * 1024 + 1)
    if not payload or len(payload) > 1024 * 1024:
        raise SystemExit(2)
    hashlib.sha256(payload).hexdigest()


if __name__ == "__main__":
    main()
