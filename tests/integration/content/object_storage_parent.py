import json
import sys
from pathlib import Path

from senly.content.simulation import start_simulated_object_storage

directory = Path(sys.argv[1])
root = Path(__file__).resolve().parents[3]
with start_simulated_object_storage(directory, root, bucket="senly-parent-recovery") as storage:
    print(json.dumps(storage.state()), flush=True)
    sys.stdin.buffer.read()
