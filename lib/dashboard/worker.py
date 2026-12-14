"""Isolated process group. Only the queue publishes files from this workspace."""
import json
from pathlib import Path
import sys

from server import apps


def emit(value):
    print(json.dumps(value), flush=True)


def process(tool, data, work):
    app = apps[tool]
    app.on_progress = lambda percent: emit(dict(percent=percent))
    if tool == 'crop':
        app.export_folder = lambda *args: work
        return app.process(data, 'queue')
    app.destination = lambda *args: work
    return app.handle(data)


if __name__ == '__main__':
    try:
        job = json.loads(sys.stdin.readline())
        emit(process(job['tool'], job['data'], Path(sys.argv[1])))
    except Exception as exc:
        emit(dict(error=str(exc) or 'Export failed.'))
