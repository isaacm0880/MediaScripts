"""Explicit optional-runtime worker; protocol matches the existing shared queue."""

import json
from pathlib import Path
import sys
import scenepack

try:
    data = json.loads(sys.stdin.readline())
    result = scenepack.process(
        data,
        Path(sys.argv[1]),
        lambda p: print(json.dumps(dict(percent=p)), flush=True),
    )
    print(json.dumps(result), flush=True)
except Exception as exc:
    print(json.dumps(dict(error=str(exc))), flush=True)
