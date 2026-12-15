"""Isolated optional AI worker using the shared newline JSON progress protocol."""
import json
from pathlib import Path
import sys
import ai_tools


def emit(value):print(json.dumps(value),flush=True)


if __name__=='__main__':
    try:
        data=json.loads(sys.stdin.readline());emit(ai_tools.process(data,Path(sys.argv[1]),lambda p:emit(dict(percent=p))))
    except Exception as exc:emit(dict(error=str(exc) or 'Optional AI worker failed'))
