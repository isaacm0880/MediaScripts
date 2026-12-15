"""Optional isolated yt-dlp runtime; system packages are never modified."""
import importlib.util
import json
import os
from pathlib import Path
import sys


def python():
    path=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/downloader-runtime/bin/python'
    return str(path) if path.is_file() else sys.executable


if __name__=='__main__':
    try:
        import download_transfer
        job=json.loads(sys.stdin.readline())
        if job['data']['action']!='update':
            import fcntl
            root=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools';root.mkdir(parents=True,exist_ok=True)
            runtime_lock=(root/'downloader-update.lock').open('a');fcntl.flock(runtime_lock,fcntl.LOCK_SH)
        def report(value):print(json.dumps(value),flush=True)
        report(download_transfer.process(job['data'],Path(sys.argv[1]),report))
    except Exception as exc:
        import download_security
        print(json.dumps(dict(error=download_security.redact(exc))),flush=True)
