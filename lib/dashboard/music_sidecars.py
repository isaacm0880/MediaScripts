"""Reviewed, backed-up sidecar creation/replacement and guarded restoration."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid


def digest(path):
    import music

    return music.filehash(Path(path))


def data(spec):
    if "asset" in spec:
        import music_art

        return music_art.asset(spec["asset"])
    return spec["text"].encode("utf8")


def plan(dest, specs):
    import music, music_art, music_lyrics

    result = []
    for spec in specs:
        spec = dict(spec)
        name = str(spec["name"]).replace("{stem}", Path(dest).stem)
        if (
            not name
            or name in (".", "..")
            or name.endswith((" ", "."))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", name)
        ):
            raise ValueError("Choose a portable sidecar filename without directories")
        suffix = Path(name).suffix.lower()
        if "asset" in spec:
            if suffix not in (".jpg", ".jpeg", ".png", ".webp"):
                raise ValueError("Artwork sidecar needs .jpg, .png or .webp")
            output = "jpeg" if suffix in (".jpg", ".jpeg") else suffix[1:]
            blob = music_art.asset(spec["asset"])
            if music_art.info(blob)["format"].lower() not in (
                output,
                "jpg" if output == "jpeg" else output,
            ):
                spec["asset"] = music_art.prepare(
                    dict(asset=spec["asset"], format=output)
                )["asset"]
        else:
            if (
                suffix not in (".lrc", ".txt")
                or len(spec.get("text", "").encode("utf8")) > 2 * 1024 * 1024
                or "\x00" in spec.get("text", "")
            ):
                raise ValueError("Invalid lyrics sidecar")
            if suffix == ".lrc":
                music_lyrics.validate(spec["text"])
        target = Path(dest).parent / name
        if target.is_symlink():
            raise ValueError("Sidecar is a symlink")
        before = digest(target) if target.exists() else None
        if before is not None and not spec.get("overwrite"):
            raise ValueError(
                "Sidecar already exists. Choose another filename or explicitly enable backed-up replacement: "
                + str(target)
            )
        payload = data(spec)
        result.append(
            dict(
                path=str(target),
                before=before,
                beforeStamp=music.stamp(target) if before is not None else None,
                after=hashlib.sha256(payload).hexdigest(),
                **{k: v for k, v in spec.items() if k in ("asset", "text")},
            )
        )
    return result


def check(spec):
    path = Path(spec["path"])
    import music

    if (
        path.is_symlink()
        or (digest(path) if path.exists() else None) != spec["before"]
        or spec.get("beforeStamp") is not None
        and (not path.exists() or music.stamp(path) != spec["beforeStamp"])
    ):
        raise ValueError("Sidecar externally changed: " + str(path))


def prepare(specs, backup_dir):
    records = []
    for spec in specs:
        check(spec)
        record = {k: spec[k] for k in ("path", "before", "after")}
        if spec["before"] is not None:
            backup = Path(backup_dir) / ("sidecar-" + uuid.uuid4().hex)
            shutil.copy2(spec["path"], backup)
            with backup.open("rb") as f:
                os.fsync(f.fileno())
            if digest(backup) != spec["before"]:
                raise ValueError("Sidecar backup verification failed")
            record["backup"] = str(backup)
        records.append(record)
    return records


def publish(spec):
    if spec.get("_state") is not None:
        import music_recovery

        return music_recovery.sidecar_publish(spec, spec["_state"], spec["_journal"])
    check(spec)
    path = Path(spec["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = data(spec)
    if hashlib.sha256(blob).hexdigest() != spec["after"]:
        raise ValueError("Reviewed sidecar content changed")
    fd, tmp = tempfile.mkstemp(prefix=".media-tools-sidecar-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        check(spec)
        if spec["before"] is None:
            # Exclusive creation works on filesystems without hard links.
            with path.open("xb") as out, open(tmp, "rb") as src:
                shutil.copyfileobj(src, out)
                out.flush()
                os.fsync(out.fileno())
        else:
            os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def check_undo(records):
    for spec in records:
        path = Path(spec["path"])
        if path.is_symlink():
            raise ValueError("Sidecar externally changed")
        current = digest(path) if path.exists() else None
        if current not in (None, spec["before"], spec["after"]):
            raise ValueError(
                "Sidecar externally changed; restoration refused: " + str(path)
            )
        if spec["before"] is not None and current != spec["before"]:
            if not spec.get("backup") or digest(spec["backup"]) != spec["before"]:
                raise ValueError("Sidecar backup missing or damaged")


def undo(records):
    check_undo(records)
    for spec in records:
        path = Path(spec["path"])
        current = digest(path) if path.exists() else None
        if current == spec["before"]:
            continue
        if spec["before"] is None:
            path.unlink(missing_ok=True)
        else:
            fd, tmp = tempfile.mkstemp(prefix=".media-tools-restore-", dir=path.parent)
            os.close(fd)
            try:
                shutil.copy2(spec["backup"], tmp)
                os.replace(tmp, path)
            finally:
                Path(tmp).unlink(missing_ok=True)
