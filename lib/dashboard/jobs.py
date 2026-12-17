"""Single writer and FIFO consumer for a local dashboard."""

from contextvars import ContextVar
import errno
import hashlib
import fcntl
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid


# Set only by an HTTP request, never by workers/recovery consumers.
web_submission_guard = ContextVar('web_submission_guard', default=None)


def check_web_submission(tool):
    guard = web_submission_guard.get()
    if guard is not None:
        guard(tool)


def _rename_noreplace(source, target):
    """Move a completed output atomically, refusing any existing destination."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, 'renameat2'):
        raise OSError(errno.ENOSYS, 'Atomic no-overwrite publication requires renameat2')
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(source), None, str(target))


def publish(source, folder):
    """Publish finished outputs without replacing a pre-existing name."""
    if source.is_dir() and not source.is_symlink():
        for i in range(10000):
            name = source.name if not i else f"{source.name} ({i})"
            target = folder / name
            try:
                _rename_noreplace(source, target)
                return str(target)
            except FileExistsError:
                continue
        raise ValueError("No free output folder name")
    if source.is_symlink() or not source.is_file() or not source.stat().st_size:
        raise ValueError("The encoder produced no output.")
    for i in range(10000):
        name = source.name if not i else f"{source.stem} ({i}){source.suffix}"
        target = folder / name
        try:
            os.link(source, target)
            return str(target)
        except FileExistsError:
            continue
        except OSError as exc:
            if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS, errno.EMLINK):
                raise
            # FAT/exFAT and some mounted filesystems cannot create hard links.
            # Workspaces are inside the destination filesystem, so use its
            # no-replace rename operation, never a check followed by replace.
            try:
                _rename_noreplace(source, target)
                return str(target)
            except FileExistsError:
                continue
    raise ValueError("No free output name.")


class Jobs:
    def __init__(self, root):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.owner = (root / "worker.lock").open("a")
        fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.lock = threading.RLock()
        self.pending = queue.Queue()
        self.active = None
        self.db = sqlite3.connect(root / "history.sqlite", check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, record TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS presets (name TEXT PRIMARY KEY, record TEXT)")
        for job in self.all():
            if job["status"] in ("queued", "running", "paused"):
                self.save(job, status="interrupted", error="Dashboard stopped. Retry explicitly.")
            if job["tool"] != "downloader" and job["status"] in ("cancelled", "interrupted") and not job.get("cleaned") and not job.get("prepared"):
                work = Path(job["folder"]) / (".media-tools-" + job["id"])
                shutil.rmtree(work, ignore_errors=True)
                self.save(job, cleaned=True)
        self.thread = threading.Thread(target=self.consume, daemon=True)
        self.thread.start()
        from download_lane import Lane
        self.downloads = Lane(self)

    def all(self):
        with self.lock:
            return [
                json.loads(row[0])
                for row in self.db.execute("SELECT record FROM jobs ORDER BY rowid DESC")
            ]

    def get(self, key):
        with self.lock:
            row = self.db.execute("SELECT record FROM jobs WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("Job no longer in history.")
            return json.loads(row[0])

    def running(self, key):
        # A cancelled record may have been cleared while its process exited.
        try:
            return self.get(key)["status"] == "running"
        except ValueError:
            return False

    def save(self, job, **updates):
        job.update(updates)
        with self.db:
            self.db.execute(
                "INSERT INTO jobs VALUES (?,?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                (job["id"], json.dumps(job)),
            )

    @staticmethod
    def source_stamp(data):
        try:
            path = Path(data['path']).resolve(strict=True)
            stat = path.stat()
            return [str(path), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
        except (KeyError, OSError, TypeError):
            return None

    @staticmethod
    def encoding_options(tool, data):
        ignored = {'choose'} | ({'time'} if tool == 'crop' else set())
        return {k: v for k, v in data.items() if k not in ignored}

    def queue_prepared(self, job, folder):
        folder = Path(folder).expanduser().resolve(strict=True)
        if not folder.is_dir():
            raise ValueError('Choose an existing output folder.')
        work = Path(job['folder']) / ('.media-tools-' + job['id'])
        if folder == work or work in folder.parents:
            raise ValueError('Choose a folder outside the saved encode workspace.')
        self.save(job, status='queued', save_folder=str(folder), error='', percent=99)
        self.pending.put(job['id'])
        return dict(job=job['id'], reused=True)

    def submit(self, tool, data, folder):
        check_web_submission(tool)
        if tool == 'downloader':return self.downloads.submit(data,folder)
        with self.lock:
            # A destination change with identical conversion settings can reuse
            # the retained encode. Changed source metadata/options require new work.
            if tool in ('crop', 'convert', 'resolve'):
                stamp = self.source_stamp(data)
                for previous in self.all():
                    if (previous['tool'] == tool and previous['status'] in ('failed', 'interrupted')
                            and previous.get('prepared') and stamp is not None
                            and previous['prepared'].get('source_stamp') == stamp
                            and self.encoding_options(tool, previous['data']) == self.encoding_options(tool, data)):
                        return self.queue_prepared(previous, folder)
        key = uuid.uuid4().hex
        with self.lock:
            self.save(
                dict(
                    id=key,
                    tool=tool,
                    data=data,
                    folder=str(folder),
                    status="queued",
                    elapsed=0,
                    created=time.time(),
                )
            )
            self.pending.put(key)
        return dict(job=key)

    def action(self, request):
        with self.lock:
            action = request["action"]
            if action == "list":
                return dict(
                    jobs=self.all(),
                    presets={
                        name: json.loads(record)
                        for name, record in self.db.execute(
                            "SELECT name,record FROM presets ORDER BY name"
                        )
                    },
                )
            if action == "preset":
                job = self.get(request["id"])
                name = request["name"].strip()
                if not 1 <= len(name) <= 80:
                    raise ValueError("Enter a preset name of 1–80 characters.")
                options = {k: v for k, v in job["data"].items() if k not in ("path", "choose")}
                if job["tool"] in ("ai","scenepack","video"):
                    for key in ("id","plan","revision","confirm","character","task","paths"):options.pop(key,None)
                    if isinstance(options.get("options"),dict):
                        options["options"]={k:v for k,v in options["options"].items() if k not in ("extra","paths")}
                if job["tool"]=="studio":
                    for key in ("clips","cuts","region"): options.pop(key,None)
                with self.db:
                    self.db.execute(
                        "INSERT INTO presets VALUES (?,?)",
                        (name, json.dumps(dict(tool=job["tool"], data=options))),
                    )
                return {}
            if action == "forget":
                with self.db:
                    self.db.execute("DELETE FROM presets WHERE name=?", (request["name"],))
                return {}
            if action == "clear":
                with self.db:
                    for job in self.all():
                        if job["status"] not in ("running", "queued", "paused") and job["tool"] != "downloader" and not job.get("prepared"):
                            self.db.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
                return {}
            job = self.get(request["id"])
            if action in ("retry","restart","retry_save"):
                check_web_submission(job["tool"])
            if job["tool"] == "downloader":return self.downloads.action(request)
            if action == 'discard_prepared' and job.get('prepared') and job['status'] in ('failed', 'interrupted', 'cancelled'):
                work = Path(job['folder']) / ('.media-tools-' + job['id'])
                try:
                    shutil.rmtree(work)
                except FileNotFoundError:
                    pass
                self.save(job, prepared=None, error='Saved encode discarded. Retry will process again.')
                return {}
            if action == 'retry_save' and job.get('prepared') and job['status'] in ('failed', 'interrupted', 'cancelled'):
                return self.queue_prepared(job, request.get('folder') or job.get('save_folder') or job['folder'])
            if action == "retry" and job["status"] in ("failed", "cancelled", "interrupted"):
                if job.get('prepared'):
                    return self.queue_prepared(job, job.get('save_folder') or job['folder'])
                return self.submit(job["tool"], job["data"], job["folder"])
            if action == "cancel" and job["status"] in ("queued", "running", "paused"):
                if job["status"] == "running" and self.active and self.active.poll() is None:
                    try:
                        os.killpg(self.active.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                self.save(
                    job,
                    status="cancelled",
                    elapsed=time.time() - job["started"] if "started" in job else 0,
                )
                return {}
            raise ValueError("Job state changed. Refresh the queue.")

    def consume(self):
        while (key := self.pending.get()) is not None:
            with self.lock:
                try:
                    job = self.get(key)
                except ValueError:
                    continue
                if job["status"] != "queued":
                    continue
                self.save(job, status="running", started=time.time())
            folder = Path(job["folder"])
            work = folder / (".media-tools-" + key)
            try:
                if not job.get('prepared'):
                    work.mkdir(mode=0o700)
                try:
                    self.execute(job, work)
                finally:
                    if not job.get('prepared'):
                        shutil.rmtree(work, ignore_errors=True)
            except Exception as exc:
                with self.lock:
                    if self.running(key):
                        self.save(
                            job,
                            status="failed",
                            error=str(exc),
                            elapsed=time.time() - job["started"],
                        )
            finally:
                with self.lock:
                    self.active = None

    def execute(self, job, work):
        key = job["id"]
        if job.get('prepared'):
            return self.save_prepared(job, work)
        source_stamp = self.source_stamp(job['data'])
        with self.lock:
            if not self.running(key):
                return
            self.active = proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("worker.py")), str(work)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
        result = {}
        with proc:
            proc.stdin.write(json.dumps(job) + "\n")
            proc.stdin.close()
            for line in proc.stdout:
                result = json.loads(line)
                with self.lock:
                    if self.running(key) and "percent" in result:
                        self.save(job, percent=result["percent"])
        with self.lock:
            if not self.running(key):
                return
            if proc.returncode or "error" in result or "output" not in result:
                raise ValueError(result.get("error") or "Worker stopped unexpectedly.")
            if not result["output"] and result.get("message"):
                self.save(
                    job,
                    status="completed",
                    result=result,
                    percent=100,
                    elapsed=time.time() - job["started"],
                )
                return
        source = Path(result['output'])
        if source.parent != work:
            raise ValueError('Unexpected output location.')
        if source.is_file() and not source.is_symlink() and source.stat().st_size:
            with source.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            receipt = dict(output=str(source), size=source.stat().st_size, sha256=digest,
                           result=result, source_stamp=source_stamp)
            with self.lock:
                if not self.running(key):
                    return
                self.save(job, prepared=receipt, percent=99)
            return self.save_prepared(job, work, verify=False)
        # Directory bundles keep their existing publication path.
        with self.lock:
            if not self.running(key):
                return
            result['output'] = publish(source, work.parent)
            self.complete(job, result)

    def complete(self, job, result):
        self.save(job, status='completed', prepared=None, result=result, error='', percent=100,
                  elapsed=time.time() - job['started'])
        if job['tool'] == 'ai':
            try:
                import ai_tools
                ai_tools.published(job['data'], result)
            except Exception as exc:
                result = dict(result, message=(result.get('message', '') +
                              ' Output saved. Updating AI result metadata failed: ' + str(exc)).strip())
                self.save(job, result=result)

    def save_prepared(self, job, work, verify=True):
        receipt = job['prepared']
        source = Path(receipt['output'])
        if source.parent != work or source.is_symlink() or not source.is_file():
            raise ValueError('Saved encode is unavailable. Discard it before processing again.')
        if source.stat().st_size != receipt['size']:
            raise ValueError('Saved encode changed. Existing files were not replaced.')
        if verify:
            with source.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != receipt['sha256']:
                    raise ValueError('Saved encode changed. Existing files were not replaced.')
        destination = Path(job.get('save_folder') or job['folder'])
        result = dict(receipt['result'])
        try:
            if source.stat().st_dev == destination.stat().st_dev:
                with self.lock:
                    if not self.running(job['id']):
                        return
                    result['output'] = publish(source, destination)
                    self.complete(job, result)
            else:
                # Copy completed bytes to a private directory on the new mount.
                # The published name appears only after the copy/hash succeeds.
                with tempfile.TemporaryDirectory(prefix='.media-tools-save-', dir=destination) as temp:
                    staged = Path(temp) / source.name
                    digest = hashlib.sha256()
                    with source.open('rb') as reader, staged.open('xb') as writer:
                        while chunk := reader.read(4 * 1024 * 1024):
                            if not self.running(job['id']):
                                return
                            writer.write(chunk)
                            digest.update(chunk)
                        writer.flush()
                        os.fsync(writer.fileno())
                    if staged.stat().st_size != receipt['size'] or digest.hexdigest() != receipt['sha256']:
                        raise ValueError('Saved encode changed during copying. No output published.')
                    with self.lock:
                        if not self.running(job['id']):
                            return
                        result['output'] = publish(staged, destination)
                        self.complete(job, result)
        except OSError as exc:
            raise ValueError('Encoding finished, but saving failed: ' + str(exc)
                             + ' Use Save encoded file in Queue to choose another folder without re-encoding.') from exc

    def close(self):
        with self.lock:
            for job in self.all():
                if job["status"] in ("queued", "running", "paused"):
                    self.save(
                        job, status="interrupted", error="Dashboard stopped. Retry explicitly."
                    )
            if self.active and self.active.poll() is None:
                try:
                    os.killpg(self.active.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.pending.put(None)
        self.downloads.stop()
        self.thread.join()
        self.db.close()
        self.owner.close()
