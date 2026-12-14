"""Isolated process group. Only the queue publishes files from this workspace."""
import json
from pathlib import Path
import sys

import audio
import images
from server import apps, MEDIA, export


def emit(value):
    print(json.dumps(value), flush=True)


def process(tool, data, work):
    if tool in ('image','background'):
        out = images.render(tool, Path(data['path']), data, work, lambda p: emit(dict(percent=p)))
        return dict(output=str(out))
    if tool == 'audio':
        return audio.process(Path(data['path']), data, work, lambda p: emit(dict(percent=p)))
    if tool in MEDIA:
        result = export(tool, data, work)
        files = [p for p in work.iterdir() if p.is_file()]
        if files:
            return dict(output=str(files[0]))
        return dict(output='', message=result['message'])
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
