"""Storage identities, durable copies and no-clobber publication on local/NAS filesystems."""

import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

UNSUPPORTED = {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EBADF}


def fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    except OSError as exc:
        if exc.errno not in UNSUPPORTED:
            raise
        return False


def mount(path):
    best = None
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            before, after = line.split(" - ", 1)
            fields = before.split()
            point = fields[4].replace("\\040", " ")
            if Path(path).is_relative_to(point) and (
                best is None or len(point) > len(best["point"])
            ):
                meta = after.split()
                best = dict(
                    point=point, id=fields[0], filesystem=meta[0], source=meta[1]
                )
    except (OSError, ValueError):
        pass
    return best


def identity(path):
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Storage is unavailable: " + str(path))
    stat = path.stat()
    return dict(device=stat.st_dev, inode=stat.st_ino, mount=mount(path))


def verify_guard(path, guard):
    current = identity(path)
    if current != guard:
        raise ValueError("Storage changed or mount disconnected: " + str(path))
    return current


def root_guard(root):
    import music

    root = Path(root).absolute()
    current = identity(root)
    with music.db() as c:
        previous = c.execute(
            "SELECT device FROM roots WHERE path=?", (str(root),)
        ).fetchone()
        if previous and previous[0] != current["device"]:
            raise ValueError("Library mount unavailable or device changed")
        saved = c.execute(
            "SELECT record FROM storage_roots WHERE path=?", (str(root),)
        ).fetchone()
        if saved and json.loads(saved[0]) != current:
            raise ValueError(
                "Storage identity changed; inspect/remount before continuing"
            )
        c.execute(
            "INSERT OR IGNORE INTO storage_roots VALUES (?,?)",
            (str(root), json.dumps(current)),
        )
    return current


def ancestor(path):
    p = Path(path)
    while not p.exists():
        if p == p.parent:
            raise ValueError("Storage parent unavailable")
        p = p.parent
    if not p.is_dir():
        p = p.parent
    return p


def space(requirements):
    grouped = {}
    for path, size in requirements:
        anchor = ancestor(path)
        device = anchor.stat().st_dev
        if device not in grouped:
            grouped[device] = [anchor, 0]
        grouped[device][1] += max(0, int(size))
    for anchor, needed in grouped.values():
        reserve = max(1024 * 1024, needed // 20)
        if shutil.disk_usage(anchor).free < needed + reserve:
            raise ValueError(
                "Insufficient disk space at "
                + str(anchor)
                + f"; need {needed + reserve} bytes free"
            )


def checksum(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sync_file(path):
    with Path(path).open("rb") as f:
        os.fsync(f.fileno())


def copy_verified(source, destination, expected=None):
    shutil.copy2(source, destination)
    sync_file(destination)
    expected = expected or checksum(source)
    if checksum(destination) != expected:
        raise ValueError("Destination integrity verification failed")
    return expected


def owned(path, owner):
    if not owner:
        return False
    path = Path(path)
    return (
        not path.is_symlink()
        and path.is_file()
        and (path.stat().st_dev, path.stat().st_ino)
        == (owner["device"], owner["inode"])
    )


def owner(path):
    stat = Path(path).stat()
    return dict(device=stat.st_dev, inode=stat.st_ino)


def prefix_matches(path, source):
    with Path(path).open("rb") as part, Path(source).open("rb") as full:
        while chunk := part.read(1024 * 1024):
            if full.read(len(chunk)) != chunk:
                return False
    return True


def publish(stage, dest, record, journal):
    """No overwrite. Keep an owned, verified staging file until the journal completes."""
    stage, dest = Path(stage), Path(dest)
    if checksum(stage) != record["after"]:
        raise ValueError("Staged destination changed")
    if dest.exists() or dest.is_symlink():
        if owned(dest, record.get("owner")) and (
            checksum(dest) == record["after"]
            or record.get("publishing")
            and prefix_matches(dest, stage)
        ):
            if checksum(dest) != record["after"]:
                with dest.open("wb") as out, stage.open("rb") as src:
                    shutil.copyfileobj(src, out)
                    out.flush()
                    os.fsync(out.fileno())
        else:
            raise ValueError("Destination occupied or externally changed: " + str(dest))
    else:
        record["publishing"] = True
        record["owner"] = owner(stage)
        journal()
        try:
            os.link(stage, dest)
            record["owner"] = owner(dest)
            journal()
        except OSError as exc:
            if exc.errno not in (
                errno.EXDEV,
                errno.EPERM,
                errno.EOPNOTSUPP,
                errno.ENOSYS,
                errno.ENOTSUP,
            ):
                raise
            with dest.open("xb") as out:
                record["owner"] = owner(dest)
                journal()
                with stage.open("rb") as src:
                    shutil.copyfileobj(src, out)
                out.flush()
                os.fsync(out.fileno())
    if checksum(dest) != record["after"]:
        raise ValueError("Published destination verification failed")
    if not fsync_dir(dest.parent):
        record["directorySyncUnsupported"] = True
    record["publishing"] = False
    record["published"] = True
    journal()


def restore_copy(
    backup, destination, expected, replace=False, state=None, journal=lambda: None
):
    """Retain journalled staging/ownership when restoration itself is interrupted."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    durable = state is not None
    state = state if state is not None else {}
    state.update(path=str(destination), after=expected)
    if checksum(backup) != expected:
        raise ValueError("Restoration backup damaged")
    if state.get("stage") and Path(state["stage"]).exists():
        if not owned(state["stage"], state.get("stageOwner")) or not prefix_matches(
            state["stage"], backup
        ):
            raise ValueError("Restoration staging data externally changed")
        tmp = state["stage"]
    else:
        fd, tmp = tempfile.mkstemp(
            prefix=".media-tools-restore-", dir=destination.parent
        )
        os.close(fd)
        state.update(stage=tmp, stageOwner=owner(tmp))
        journal()
    try:
        if checksum(tmp) != expected:
            copy_verified(backup, tmp, expected)
        if replace:
            os.replace(tmp, destination)
            fsync_dir(destination.parent)
            state["published"] = True
            journal()
        else:
            publish(tmp, destination, state, journal)
    except BaseException:
        if not durable:
            Path(tmp).unlink(missing_ok=True)
        raise
    Path(tmp).unlink(missing_ok=True)
