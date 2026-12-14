"""Versioned per-file transactions with recoverable, verified no-overwrite publication."""

import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

import music
import music_storage as storage
import music_sidecars


def load(key):
    with music.db() as c:
        row = c.execute("SELECT record FROM transactions WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Recovery record unavailable")
    return json.loads(row[0])


def save(key, record):
    with music.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO transactions VALUES (?,?)",
            (key, json.dumps(record)),
        )


def guards(record):
    for root, key in [
        ("sourceRoot", "sourceGuard"),
        ("destRoot", "destGuard"),
        ("backupRoot", "backupGuard"),
    ]:
        if record.get(root):
            storage.verify_guard(record[root], record[key])


def check_source(record):
    p = Path(record["path"])
    if (
        p.is_symlink()
        or not p.is_file()
        or music.stamp(p) != record["sourceStamp"]
        or storage.checksum(p) != record["before"]
    ):
        raise ValueError("Source externally changed; recovery refused")


def lock_check(row):
    locks = set(music.settings().get("locks", []))
    if "lyrics" in locks:
        locks.update(("syncedlyrics", "instrumental"))
    if (
        set(row["changes"]) & locks
        or row.get("art")
        and locks & {"artwork", "pictures", "art"}
        or any("asset" in s for s in row.get("sidecars", []))
        and locks & {"artwork", "pictures", "art"}
        or any("text" in s for s in row.get("sidecars", []))
        and locks & {"lyrics", "syncedlyrics"}
        or "plain" in row.get("nativeLyrics", {})
        and "lyrics" in locks
        or "synced" in row.get("nativeLyrics", {})
        and "syncedlyrics" in locks
    ):
        raise ValueError("Field locks changed. Review a new plan before writing.")


def side_sources(row):
    for companion in row.get("companions", []):
        p = Path(companion["path"])
        if (
            p.is_symlink()
            or not p.is_file()
            or music.stamp(p) != companion["stamp"]
            or storage.checksum(p) != companion["before"]
        ):
            raise ValueError("Companion file externally changed")


def initial(row, plan_id):
    p, dest = Path(row["path"]), Path(row["dest"])
    for root, key in [("sourceRoot", "sourceGuard"), ("destRoot", "destGuard")]:
        if row.get(root):
            storage.verify_guard(row[root], row[key])
    if p.is_symlink() or not p.is_file() or music.stamp(p) != row["stamp"]:
        raise ValueError("External modification or unavailable source: " + str(p))
    if row.get("art", {}).get("folder") and "operations" not in row["art"]:
        raise ValueError(
            "Artwork export plan predates sidecar journalling. Review a new plan."
        )
    lock_check(row)
    side_sources(row)
    for side in row.get("sidecars", []):
        music_sidecars.check(side)
    cfg = music.settings()
    backup_root = (
        Path(cfg.get("backup") or music.home() / "backups").expanduser().absolute()
    )
    if not cfg.get("backup"):
        backup_root.mkdir(exist_ok=True, parents=True)
    backup_guard = storage.root_guard(backup_root)
    size = p.stat().st_size
    requirements = [
        (p.parent, size),
        (backup_root, size),
        (dest.parent, size if dest != p else 0),
    ]
    for side in row.get("sidecars", []):
        payload = music_sidecars.data(side)
        requirements.append((Path(side["path"]).parent, len(payload) * 2))
        if side["before"]:
            requirements.append((backup_root, Path(side["path"]).stat().st_size))
    for companion in row.get("companions", []):
        amount = Path(companion["path"]).stat().st_size
        requirements.extend(
            [(backup_root, amount), (Path(companion["dest"]).parent, amount * 2)]
        )
    storage.space(requirements)
    before = storage.checksum(p)
    backup = backup_root / uuid.uuid4().hex
    storage.copy_verified(p, backup, before)
    if music.stamp(p) != row["stamp"]:
        raise ValueError("Source changed during backup")
    record = dict(
        version=2,
        plan=plan_id,
        path=str(p),
        dest=str(dest),
        backup=str(backup),
        before=before,
        time=time.time(),
        status="prepared",
        phase="backed_up",
        row=row,
        sourceStamp=row["stamp"],
        sourceRoot=row.get("sourceRoot", row.get("root", str(p.parent))),
        sourceGuard=row.get("sourceGuard") or storage.identity(p.parent),
        destRoot=row.get("destRoot", str(dest.parent)),
        destGuard=row.get("destGuard") or storage.identity(dest.parent),
        backupRoot=str(backup_root),
        backupGuard=backup_guard,
        sidecars=music_sidecars.prepare(row.get("sidecars", []), backup_root),
        companions=[],
    )
    for companion in row.get("companions", []):
        name = backup_root / ("companion-" + uuid.uuid4().hex)
        storage.copy_verified(companion["path"], name, companion["before"])
        record["companions"].append(
            dict(companion, backup=str(name), after=companion["before"])
        )
    return record


def temp_file(parent, suffix, record, key, field, journal):
    fd, name = tempfile.mkstemp(
        prefix=".media-tools-" + field + "-", suffix=suffix, dir=parent
    )
    os.close(fd)
    record[field] = name
    record[field + "Owner"] = storage.owner(name)
    journal()
    return Path(name)


def build(record, journal):
    guards(record)
    row = record["row"]
    lock_check(row)
    p = Path(record["path"])
    if (
        record.get("temporary")
        and Path(record["temporary"]).is_file()
        and record.get("after")
        and storage.owned(record["temporary"], record.get("temporaryOwner"))
        and storage.checksum(record["temporary"]) == record["after"]
    ):
        return Path(record["temporary"])
    if storage.checksum(record["backup"]) != record["before"]:
        raise ValueError("Original backup damaged")
    if record.get("temporary") and storage.owned(
        record["temporary"], record.get("temporaryOwner")
    ):
        Path(record["temporary"]).unlink()
    tmp = temp_file(p.parent, p.suffix, record, None, "temporary", journal)
    storage.copy_verified(record["backup"], tmp, record["before"])
    music.save_tags(tmp, row["changes"])
    if row.get("art"):
        import music_art

        music_art.edit(tmp, row["art"])
    if row.get("nativeLyrics"):
        import music_lyrics

        music_lyrics.write_native(tmp, row["nativeLyrics"])
    if music.audiohash(tmp) != row["hash"]:
        raise ValueError("Audio packet integrity check failed")
    storage.sync_file(tmp)
    record["after"] = storage.checksum(tmp)
    record["phase"] = "rendered"
    journal()
    return tmp


def stage_copy(source, target, record, journal, expected):
    target = Path(target)
    if (
        record.get("stage")
        and storage.owned(record["stage"], record.get("stageOwner"))
        and storage.checksum(record["stage"]) == expected
    ):
        return Path(record["stage"])
    fd, name = tempfile.mkstemp(prefix=".media-tools-move-", dir=target.parent)
    os.close(fd)
    record["stage"] = name
    record["stageOwner"] = storage.owner(name)
    journal()
    storage.copy_verified(source, name, expected)
    return Path(name)


def sidecar_publish(spec, state, journal):
    path = Path(spec["path"])
    blob = music_sidecars.data(spec)
    import hashlib

    if hashlib.sha256(blob).hexdigest() != spec["after"]:
        raise ValueError("Sidecar preview asset changed")
    current = (
        storage.checksum(path) if path.is_file() and not path.is_symlink() else None
    )
    if current == spec["after"] and (state.get("published") or state.get("publishing")):
        state["published"] = True
        state["publishing"] = False
        journal()
        return
    if state.get("published"):
        raise ValueError("Published sidecar externally changed")
    if not state.get("stage"):
        music_sidecars.check(spec)
        fd, name = tempfile.mkstemp(prefix=".media-tools-sidecar-", dir=path.parent)
        os.close(fd)
        state["stage"] = name
        state["stageOwner"] = storage.owner(name)
        journal()
    if not state.get("stageReady"):
        if not storage.owned(state["stage"], state.get("stageOwner")):
            raise ValueError("Sidecar staging file replaced externally")
        if not blob.startswith(Path(state["stage"]).read_bytes()):
            raise ValueError("Sidecar staging data changed externally")
        with Path(state["stage"]).open("wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        state["stageReady"] = True
        journal()
    if spec["before"] is None:
        storage.publish(state["stage"], path, state, journal)
    else:
        music_sidecars.check(spec)
        state["publishing"] = True
        journal()
        os.replace(state["stage"], path)
        if storage.checksum(path) != state["after"]:
            raise ValueError("Sidecar publication failed integrity check")
        storage.fsync_dir(path.parent)
        state["publishing"] = False
        state["published"] = True
        journal()


def clean_temps(record):
    states = [record, *record.get("sidecars", []), *record.get("companions", [])]
    states += [state["restoration"] for state in states if state.get("restoration")]
    for state in states:
        for field in ("temporary", "stage"):
            path = state.get(field)
            owner = state.get(field + "Owner")
            if path and storage.owned(path, owner):
                Path(path).unlink()
                storage.fsync_dir(Path(path).parent)


def update_index(record, restored=False):
    path = Path(record["path"] if restored else record["dest"])
    other = record["dest"] if restored else record["path"]
    root = record["sourceRoot"] if restored else record["destRoot"]
    try:
        tags, duration, art = music.read(path)
        stamp = music.stamp(path)
        with music.db() as c:
            if str(path) != other:
                c.execute("DELETE FROM tracks WHERE path=?", (other,))
            c.execute(
                "INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    str(path),
                    root,
                    stamp,
                    json.dumps(tags),
                    path.stat().st_size,
                    duration,
                    int(art),
                    record["row"]["hash"],
                    "",
                ),
            )
        import music_state

        music_state.advance_draft(
            record["row"].get("draftKey"),
            record["row"].get("draftRevision"),
            str(path),
            stamp,
        )
        for reference in record["row"].get("sourceDrafts", []):
            music_state.advance_draft(
                reference["key"], reference["revision"], str(path), stamp
            )
    except (ValueError, OSError) as exc:
        record["indexWarning"] = str(exc)


def finish(key, record):
    def journal():
        save(key, record)

    guards(record)
    p, dest = Path(record["path"]), Path(record["dest"])
    if record["status"] == "restored":
        raise ValueError("Operation already restored")
    row = record["row"]
    lock_check(row)
    if (
        record.get("after")
        and dest.is_file()
        and not dest.is_symlink()
        and storage.checksum(dest) == record["after"]
    ):
        # Destination can already be complete after a process interruption.
        if (
            dest != p
            and not record.get("published")
            and not storage.owned(dest, record.get("owner"))
        ):
            raise ValueError("Destination is not owned by this operation")
        record["published"] = True
    else:
        if dest == p:
            check_source(record)
        elif dest.exists() and not storage.owned(dest, record.get("owner")):
            raise ValueError("Destination occupied by another file")
        tmp = build(record, journal)
        guards(record)
        if dest == p:
            check_source(record)
            os.replace(tmp, p)
            storage.fsync_dir(p.parent)
            record["published"] = True
            journal()
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            staged = stage_copy(tmp, dest, record, journal, record["after"])
            record["phase"] = "destination_ready"
            journal()
            storage.publish(staged, dest, record, journal)
    if storage.checksum(dest) != record["after"]:
        raise ValueError("Destination changed after publication")
    for index, companion in enumerate(record.get("companions", [])):
        target = Path(companion["dest"])
        target.parent.mkdir(parents=True, exist_ok=True)
        if not companion.get("published"):
            source = Path(companion["path"])
            if (
                source.exists()
                and storage.checksum(source) != companion["before"]
                and not restoring_partial(source, companion)
            ):
                raise ValueError("Companion source externally changed")
            stage = stage_copy(
                companion["backup"], target, companion, journal, companion["after"]
            )
            storage.publish(stage, target, companion, journal)
        elif not target.is_file() or storage.checksum(target) != companion["after"]:
            raise ValueError("Companion destination externally changed")
    for spec, state in zip(row.get("sidecars", []), record.get("sidecars", [])):
        # Keep the 4C failure-injection and publication contract for the first attempt.
        if (
            not state.get("publishing")
            and not state.get("published")
            and not state.get("stage")
        ):
            state["publishing"] = True
            journal()
            music_sidecars.publish(dict(spec, _state=state, _journal=journal))
            state["published"] = True
            state["publishing"] = False
            journal()
        else:
            sidecar_publish(spec, state, journal)
    guards(record)
    if storage.checksum(dest) != record["after"]:
        raise ValueError("Destination integrity changed; source retained")
    for state in [*record.get("companions", []), *record.get("sidecars", [])]:
        target = Path(state.get("dest", state["path"]))
        if (
            target.is_symlink()
            or not target.is_file()
            or storage.checksum(target) != state["after"]
        ):
            raise ValueError("Related destination changed; sources retained")
    if dest != p:
        for companion in record.get("companions", []):
            source = Path(companion["path"])
            if source.exists():
                if (
                    source.is_symlink()
                    or music.stamp(source) != companion["stamp"]
                    or storage.checksum(source) != companion["before"]
                ):
                    raise ValueError(
                        "Companion source externally changed; originals retained"
                    )
        if p.exists():
            check_source(record)
        record["phase"] = "destinations_verified"
        journal()
        for companion in record.get("companions", []):
            source = Path(companion["path"])
            if source.exists():
                source.unlink()
                storage.fsync_dir(source.parent)
        if p.exists():
            p.unlink()
            storage.fsync_dir(p.parent)
    update_index(record)
    record["status"] = "completed"
    record["phase"] = "completed"
    record.pop("error", None)
    journal()
    clean_temps(record)
    return dict(message="Operation completed with verified destinations.")


def execute(plan_id):
    with music.db() as c:
        row = c.execute("SELECT record FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise ValueError("Review a new plan before writing")
        rows = json.loads(row[0])
        previous = c.execute(
            "SELECT record FROM plan_states WHERE id=?", (plan_id,)
        ).fetchone()
        state = json.loads(previous[0]) if previous else dict(transactions={})
    if state.get("completed"):
        raise ValueError("Plan already completed; review a new plan")
    for index, row in enumerate(rows):
        key = state["transactions"].get(str(index))
        if key:
            record = load(key)
            if record["status"] == "completed":
                continue
            raise ValueError(
                "An interrupted transaction exists. Inspect Recovery before resuming or restoring it."
            )
        record = initial(row, plan_id)
        key = uuid.uuid4().hex
        save(key, record)
        state["transactions"][str(index)] = key
        with music.db() as c:
            c.execute(
                "INSERT OR REPLACE INTO plan_states VALUES (?,?)",
                (plan_id, json.dumps(state)),
            )
        try:
            finish(key, record)
        except Exception as exc:
            record["error"] = str(exc)
            save(key, record)
            raise
    state["completed"] = True
    with music.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO plan_states VALUES (?,?)",
            (plan_id, json.dumps(state)),
        )
    return dict(
        output="",
        message=f"Updated {len(rows)} files. Originals and companions backed up.",
    )


def own_partial(path, record):
    stage = record.get("stage")
    return (
        record.get("publishing")
        and stage
        and storage.owned(path, record.get("owner"))
        and Path(stage).is_file()
        and storage.checksum(stage) == record["after"]
        and storage.prefix_matches(path, stage)
    )


def restoring_partial(path, record):
    return own_partial(path, record.get("restoration", {}))


def preflight_restore(record, verify_roots=True):
    if verify_roots:
        guards(record)
    p, dest = Path(record["path"]), Path(record["dest"])
    if storage.checksum(record["backup"]) != record["before"]:
        raise ValueError("Backup damaged")
    if p.is_symlink() or dest.is_symlink():
        raise ValueError("External symlink prevents restoration")
    if (
        p != dest
        and p.exists()
        and storage.checksum(p) != record["before"]
        and not restoring_partial(p, record)
    ):
        raise ValueError("Original name is occupied or externally changed")
    if (
        dest.exists()
        and storage.checksum(dest) not in (record.get("after"), record["before"])
        and not own_partial(dest, record)
    ):
        raise ValueError("External changes prevent automatic restoration")
    for side in record.get("sidecars", []):
        if restoring_partial(side["path"], side):
            continue
        if (
            side.get("before") is None
            and Path(side["path"]).exists()
            and own_partial(side["path"], side)
        ):
            continue
        music_sidecars.check_undo([side])
    for companion in record.get("companions", []):
        source, target = Path(companion["path"]), Path(companion["dest"])
        if source.is_symlink() or target.is_symlink():
            raise ValueError("External companion symlink")
        if (
            source.exists()
            and storage.checksum(source) != companion["before"]
            and not restoring_partial(source, companion)
        ):
            raise ValueError("Companion original externally changed")
        if (
            target.exists()
            and storage.checksum(target) != companion["after"]
            and not own_partial(target, companion)
        ):
            raise ValueError("Companion destination externally changed")
        if storage.checksum(companion["backup"]) != companion["before"]:
            raise ValueError("Companion backup damaged")


def restore(key):
    record = load(key)
    if record["status"] == "restored":
        raise ValueError("Already restored")
    preflight_restore(record)
    p, dest = Path(record["path"]), Path(record["dest"])
    record["status"] = "restoring"
    save(key, record)
    if not p.exists() or storage.checksum(p) != record["before"]:
        storage.restore_copy(
            record["backup"],
            p,
            record["before"],
            replace=p == dest and p.exists(),
            state=record.setdefault("restoration", {}),
            journal=lambda: save(key, record),
        )
    if dest != p and dest.exists():
        dest.unlink()
        storage.fsync_dir(dest.parent)
    for companion in record.get("companions", []):
        source, target = Path(companion["path"]), Path(companion["dest"])
        if not source.exists() or storage.checksum(source) != companion["before"]:
            storage.restore_copy(
                companion["backup"],
                source,
                companion["before"],
                state=companion.setdefault("restoration", {}),
                journal=lambda: save(key, record),
            )
        if target.exists():
            target.unlink()
            storage.fsync_dir(target.parent)
    for side in record.get("sidecars", []):
        path = Path(side["path"])
        current = storage.checksum(path) if path.is_file() else None
        if current == side["before"]:
            continue
        if side["before"] is None:
            path.unlink(missing_ok=True)
            storage.fsync_dir(path.parent)
        else:
            storage.restore_copy(
                side["backup"],
                path,
                side["before"],
                replace=path.exists() and not restoring_partial(path, side),
                state=side.setdefault("restoration", {}),
                journal=lambda: save(key, record),
            )
    clean_temps(record)
    update_index(record, True)
    record["status"] = "restored"
    record["phase"] = "restored"
    record.pop("error", None)
    save(key, record)
    return dict(
        output="",
        message="Original metadata, paths and companion files restored. Library index refreshed.",
    )


def revalidate(key):
    import copy

    record = copy.deepcopy(load(key))
    if record.get("version") != 2:
        raise ValueError("Legacy records require manual storage validation")
    if storage.checksum(record["backup"]) != record["before"]:
        raise ValueError("Backup damaged")
    states = [record, *record.get("companions", []), *record.get("sidecars", [])]
    states += [state["restoration"] for state in states if state.get("restoration")]
    for state in states:
        target = Path(state.get("dest", state["path"]))
        staged = Path(state.get("stage", "/nonexistent-media-stage"))
        if (
            state.get("after")
            and staged.is_file()
            and not staged.is_symlink()
            and storage.checksum(staged) == state["after"]
        ):
            state["stageOwner"] = storage.owner(staged)
        if target.is_file() and not target.is_symlink():
            current = storage.checksum(target)
            if (
                current == state.get("after")
                or state.get("publishing")
                and staged.is_file()
                and storage.checksum(staged) == state.get("after")
                and storage.prefix_matches(target, staged)
            ):
                state["owner"] = storage.owner(target)
        if (
            state.get("stamp")
            and Path(state["path"]).is_file()
            and storage.checksum(state["path"]) == state.get("before")
        ):
            state["stamp"] = music.stamp(Path(state["path"]))
    p = Path(record["path"])
    if p.is_file() and storage.checksum(p) == record["before"]:
        record["sourceStamp"] = music.stamp(p)
    for spec in record["row"].get("sidecars", []):
        path = Path(spec["path"])
        if (
            path.is_file()
            and not path.is_symlink()
            and storage.checksum(path) == spec["before"]
        ):
            spec["beforeStamp"] = music.stamp(path)
    preflight_restore(record, False)
    for root, key_name in [
        ("sourceRoot", "sourceGuard"),
        ("destRoot", "destGuard"),
        ("backupRoot", "backupGuard"),
    ]:
        current = storage.identity(record[root])
        record[key_name] = current
        with music.db() as c:
            c.execute(
                "INSERT OR REPLACE INTO storage_roots VALUES (?,?)",
                (record[root], json.dumps(current)),
            )
            c.execute(
                "UPDATE roots SET device=? WHERE path=?",
                (current["device"], record[root]),
            )
    record["storageRevalidated"] = time.time()
    save(key, record)
    return dict(
        output="",
        message="Known file contents and current mounts revalidated. Inspect again before resuming/restoring.",
    )


def recover(d):
    if d.get("confirm") is not True:
        raise ValueError("Confirm the inspected recovery operation first")
    if d.get("mode") not in ("resume", "restore", "revalidate"):
        raise ValueError("Choose resume, restore or revalidate explicitly")
    key = d["id"]
    record = load(key)
    if record.get("version") != 2:
        if d.get("mode") == "restore":
            result = music.undo(key)
            result.setdefault("output", "")
            return result
        raise ValueError("Older journal records support restoration only")
    with (music.home() / "write.lock").open("a") as handle:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX)
        if d.get("mode") == "revalidate":
            return revalidate(key)
        if d.get("mode") == "restore" or record["status"] == "restoring":
            return restore(key)
        if record["status"] == "completed":
            raise ValueError("Already completed")
        try:
            return dict(output="", **finish(key, record))
        except Exception as exc:
            record["error"] = str(exc)
            save(key, record)
            raise


def inspect(d):
    with music.db() as c:
        rows = [
            dict(id=r["id"], **json.loads(r["record"]))
            for r in c.execute("SELECT * FROM transactions ORDER BY rowid DESC")
        ]
    report = []
    if d.get("id"):
        rows = [r for r in rows if r["id"] == d["id"]]
    total = len(
        [
            r
            for r in rows
            if d.get("all")
            or d.get("id")
            or r["status"] not in ("completed", "restored")
        ]
    )
    rows = (
        rows[max(0, int(d.get("offset", 0))) : max(0, int(d.get("offset", 0))) + 100]
        if d.get("all")
        else [
            r
            for r in rows
            if d.get("id") or r["status"] not in ("completed", "restored")
        ][max(0, int(d.get("offset", 0))) : max(0, int(d.get("offset", 0))) + 100]
    )
    for record in rows:
        if (
            not d.get("all")
            and not d.get("id")
            and record["status"] in ("completed", "restored")
        ):
            continue
        problems = []
        try:
            if not d.get("quick"):
                guards(record)
            if not d.get("quick") and record.get("version") == 2:
                preflight_restore(record)
        except (ValueError, OSError) as exc:
            problems.append(str(exc))
        report.append(
            dict(
                id=record["id"],
                path=record["path"],
                dest=record["dest"],
                status=record["status"],
                phase=record.get("phase", "legacy"),
                error=record.get("error"),
                problems=problems,
                backup=record["backup"],
                record=record,
                canResume=record.get("version") == 2
                and record["status"] not in ("completed", "restored")
                and not problems,
            )
        )
    return dict(rows=report, total=total)
