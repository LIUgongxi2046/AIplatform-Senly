import os
import sys
from threading import Event
from uuid import UUID, uuid4

from senly.runtime.queue import RuntimeQueue
from sqlalchemy import create_engine

engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
lease = RuntimeQueue(engine).claim(
    UUID(sys.argv[1]), UUID(sys.argv[2]), "simulation-compute", uuid4(), 2
)
if lease is None:
    raise RuntimeError("Worker没有取得作业执行资格")
print(lease.model_dump_json(), flush=True)
Event().wait(60)
raise TimeoutError("受控停止信号尚未送达")
