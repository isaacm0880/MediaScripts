"""Read-only SQLite library index and reviewed, recoverable metadata writes."""

import fcntl
import functools
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess as sp
import tempfile
import time
import uuid

EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".aiff", ".ape", ".wv"}
FIELDS = "title artist albumartist album genre date originaldate tracknumber discnumber composer copyright organization label catalognumber bpm isrc comment lyrics syncedlyrics instrumental musicbrainz_trackid musicbrainz_albumid musicbrainz_artistid musicbrainz_albumartistid".split()


def home():
    p = (
        Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        / "media-tools/music"
    )
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def db():
    class Connection(sqlite3.Connection):
        def __exit__(self, *args):
            try:
                return super().__exit__(*args)
            finally:
                self.close()

    c = sqlite3.connect(home() / "library.sqlite", timeout=30, factory=Connection)
    c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY,device INTEGER);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS tracks(path TEXT PRIMARY KEY,root TEXT,stamp TEXT,tags TEXT,size INTEGER,duration REAL,art INTEGER,hash TEXT,error TEXT);
    CREATE TABLE IF NOT EXISTS transactions(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS enrichments(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS storage_roots(path TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS plan_states(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS drafts(key TEXT PRIMARY KEY,record BLOB,updated REAL);
    CREATE TABLE IF NOT EXISTS object_times(kind TEXT,id TEXT,created REAL,PRIMARY KEY(kind,id));
    CREATE INDEX IF NOT EXISTS tracks_root ON tracks(root);
    CREATE INDEX IF NOT EXISTS tracks_hash ON tracks(hash);
    CREATE INDEX IF NOT EXISTS tracks_album ON tracks(json_extract(tags,'$.album[0]'));
    CREATE INDEX IF NOT EXISTS tracks_artist ON tracks(json_extract(tags,'$.artist[0]'));
    CREATE INDEX IF NOT EXISTS tracks_genre ON tracks(json_extract(tags,'$.genre[0]'));
    CREATE INDEX IF NOT EXISTS tracks_year ON tracks(substr(json_extract(tags,'$.date[0]'),1,4));""")
    return c


def settings(values=None):
    import music_state

    if values is not None:
        music_state.validate(values)
    with db() as c:
        if values is not None:
            for k, v in values.items():
                c.execute(
                    "INSERT OR REPLACE INTO settings VALUES (?,?)", (k, json.dumps(v))
                )
        return {
            **__import__("copy").deepcopy(music_state.DEFAULTS),
            **{
                r["key"]: json.loads(r["value"])
                for r in c.execute("SELECT * FROM settings")
            },
        }


def stamp(p):
    s = p.stat()
    return f"{s.st_dev}:{s.st_ino}:{s.st_size}:{s.st_mtime_ns}:{s.st_ctime_ns}"


def filehash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def audiohash(p):
    r = sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(p),
            "-map",
            "0:a",
            "-c",
            "copy",
            "-f",
            "hash",
            "-",
        ],
        capture_output=True,
    )
    if r.returncode:
        raise ValueError(r.stderr.decode(errors="replace")[-700:])
    return r.stdout.decode().strip()


def read(p):
    import mutagen

    raw = mutagen.File(p)
    easy = mutagen.File(p, easy=True)
    if raw is None or easy is None:
        raise ValueError("Unsupported audio format")
    import music_tags

    tags = music_tags.text_tags(raw, easy)
    art = bool(
        getattr(raw, "pictures", [])
        or (
            raw.tags
            and (
                any(str(key).lower().startswith("cover art") for key in raw.tags)
                or raw.tags.get("covr")
                or raw.tags.get("metadata_block_picture")
                or getattr(raw.tags, "getall", lambda k: [])("APIC")
            )
        )
    )
    import music_tags

    tags.update(music_tags.extra(raw))
    return tags, raw.info.length, art


def scan(root, report=lambda p: None):
    root = Path(root).expanduser().absolute()
    if not root.is_dir():
        return {"message": "Unavailable library " + str(root)}
    with db() as c:
        previous = c.execute(
            "SELECT device FROM roots WHERE path=?", (str(root),)
        ).fetchone()
        device = root.stat().st_dev
        if previous and previous["device"] != device:
            return dict(
                message="Library device changed or mount unavailable. Indexed entries retained. Remove the saved library identity to register a new device."
            )
        c.execute("INSERT OR IGNORE INTO roots VALUES (?,?)", (str(root), device))
    import music_storage

    root_identity = music_storage.root_guard(root)
    import fnmatch

    scan_preferences = settings()
    excluded = []
    extensions = {
        str(ext).lower() if str(ext).startswith(".") else "." + str(ext).lower()
        for ext in scan_preferences.get("scanExtensions", [])
    } or EXTENSIONS
    count = 0
    errors = []
    seen = set()
    with db() as c:
        for folder, dirs, files in os.walk(
            root, followlinks=False, onerror=lambda e: errors.append(str(e))
        ):
            keep = []
            for directory in dirs:
                candidate = Path(folder) / directory
                relative = str(candidate.relative_to(root))
                if directory.startswith(".media-tools") or any(
                    fnmatch.fnmatch(directory, pattern)
                    or fnmatch.fnmatch(relative, pattern)
                    for pattern in scan_preferences.get("scanExclude", [])
                ):
                    excluded.append(candidate)
                else:
                    keep.append(directory)
            dirs[:] = keep
            for name in files:
                p = Path(folder) / name
                if (
                    p.name.startswith(".media-tools")
                    or p.suffix.lower() not in extensions
                    or p.is_symlink()
                ):
                    continue
                seen.add(str(p))
                old = c.execute(
                    "SELECT stamp FROM tracks WHERE path=?", (str(p),)
                ).fetchone()
                try:
                    st = stamp(p)
                    if old and old["stamp"] == st:
                        continue
                    tags, duration, art = read(p)
                    digest = audiohash(p)
                    if stamp(p) != st:
                        raise ValueError("File changed during scan")
                    c.execute(
                        "INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                        (
                            str(p),
                            str(root),
                            st,
                            json.dumps(tags),
                            p.stat().st_size,
                            duration,
                            int(art),
                            digest,
                            "",
                        ),
                    )
                    count += 1
                    if count % 25 == 0:
                        report(0)
                except Exception as e:
                    errors.append(str(p) + ": " + str(e))
        music_storage.verify_guard(root, root_identity)
        if not errors:
            for row in c.execute(
                "SELECT path FROM tracks WHERE root=?", (str(root),)
            ).fetchall():
                if (
                    row["path"] not in seen
                    and Path(row["path"]).suffix.lower() in extensions
                    and not any(
                        Path(row["path"]).is_relative_to(folder) for folder in excluded
                    )
                ):
                    c.execute("DELETE FROM tracks WHERE path=?", (row["path"],))
    return dict(message=f"Indexed {count} changed files. " + "\n".join(errors))


# Album identities retain release IDs and dates so editions are not merged.
ALBUM_KEY = """CASE WHEN coalesce(json_extract(tags,'$.musicbrainz_albumid[0]'),'')<>''
THEN json_array('release',json_extract(tags,'$.musicbrainz_albumid[0]'))
ELSE json_array('tags',coalesce(json_extract(tags,'$.albumartist'),json_extract(tags,'$.artist'),'[]'),
coalesce(json_extract(tags,'$.album'),'[]'),coalesce(json_extract(tags,'$.date[0]'),'')) END"""

SORTS = {
    "path": "path",
    "size": "size",
    "duration": "duration",
    **{
        k: "json_extract(tags,'$." + k + "[0]')"
        for k in ("title", "artist", "album", "genre", "date")
    },
}


def like_literal(value):
    return str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def library_query(d):
    clauses, args = ["1=1"], []
    if d.get("search"):
        query = "%" + like_literal(d["search"]) + "%"
        clauses.append("(path LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\')")
        args.extend([query, query])
    filters = d.get("filters") or {}
    for key, value in filters.items():
        if key in ("artist", "album", "genre"):
            clauses.append(
                "EXISTS(SELECT 1 FROM json_each(tracks.tags,?) WHERE value=?)"
            )
            args.extend(["$." + key, value])
        elif key == "year":
            clauses.append("substr(json_extract(tags,'$.date[0]'),1,4)=?")
            args.append(str(value))
        elif key == "folder":
            clauses.append("path LIKE ? ESCAPE '\\'")
            args.append(like_literal(str(value).rstrip("/")) + "/%")
        else:
            raise ValueError("Invalid library filter")
    if d.get("album") is not None:
        clauses.append(ALBUM_KEY + "=?")
        args.append(d["album"])
    if "albums" in d:
        clauses.append(ALBUM_KEY + " IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(d["albums"]))
    flag = d.get("flag")
    if flag == "art":
        clauses.append("art=0")
    elif flag == "tags":
        clauses.append(
            "(json_extract(tags,'$.title[0]') IS NULL OR json_extract(tags,'$.title[0]')='' OR json_extract(tags,'$.artist[0]') IS NULL OR json_extract(tags,'$.album[0]') IS NULL)"
        )
    elif flag == "duplicates":
        clauses.append(
            "hash IN (SELECT hash FROM tracks WHERE hash<>'' GROUP BY hash HAVING count(*)>1)"
        )
    return " AND ".join(clauses), args


def order_by(d):
    key = d.get("sort", "path")
    if key not in SORTS:
        raise ValueError("Invalid sort")
    return SORTS[key] + (" DESC" if d.get("desc") else " ASC") + ",path ASC"


def listing(d):
    where, args = library_query(d)
    with db() as c:
        rows = c.execute(
            "SELECT * FROM tracks WHERE "
            + where
            + " ORDER BY "
            + order_by(d)
            + " LIMIT 200 OFFSET ?",
            (*args, max(0, int(d.get("offset", 0)))),
        ).fetchall()
        stats = dict(
            c.execute(
                "SELECT count(*) AS files,coalesce(sum(size),0) AS bytes,coalesce(sum(duration),0) AS seconds FROM tracks"
            ).fetchone()
        )
        total = c.execute(
            "SELECT count(*) FROM tracks WHERE " + where, args
        ).fetchone()[0]
    return dict(
        rows=[dict(r, tags=json.loads(r["tags"])) for r in rows],
        stats=stats,
        total=total,
        fields=FIELDS,
    )


def albums(d):
    where, args = library_query(d)
    # Match albums with the active filter, then count every track in each album.
    sql = (
        "WITH matched AS (SELECT DISTINCT "
        + ALBUM_KEY
        + " AS identity FROM tracks WHERE "
        + where
        + ") "
    )
    sql += (
        "SELECT "
        + ALBUM_KEY
        + " AS identity,min(path) AS path,count(*) AS count,min(tags) AS tags,sum(size) AS size,sum(duration) AS duration FROM tracks WHERE "
        + ALBUM_KEY
        + " IN (SELECT identity FROM matched) GROUP BY identity"
    )
    with db() as c:
        total = c.execute("SELECT count(*) FROM (" + sql + ")", args).fetchone()[0]
        rows = c.execute(
            sql + " ORDER BY " + order_by(d) + ",identity LIMIT 60 OFFSET ?",
            (*args, max(0, int(d.get("offset", 0)))),
        ).fetchall()
    return dict(rows=[dict(r, tags=json.loads(r["tags"])) for r in rows], total=total)


def indexed_rows(paths):
    # JSON avoids SQLite's host parameter limit for large explicit selections.
    unique = list(dict.fromkeys(paths))
    with db() as c:
        rows = c.execute(
            "SELECT tracks.* FROM json_each(?) AS selected JOIN tracks ON tracks.path=selected.value ORDER BY CAST(selected.key AS INTEGER)",
            (json.dumps(unique),),
        ).fetchall()
    if len(rows) != len(unique):
        raise ValueError(
            "Some selected files are no longer indexed. Rescan and select again."
        )
    return [dict(r, tags=json.loads(r["tags"])) for r in rows]


def selection(d):
    if "paths" in d:
        records = indexed_rows(d["paths"])
    else:
        where, args = library_query(d.get("query", d))
        with db() as c:
            records = [
                dict(r, tags=json.loads(r["tags"]))
                for r in c.execute(
                    "SELECT * FROM tracks WHERE "
                    + where
                    + " ORDER BY "
                    + order_by(d.get("query", d)),
                    args,
                )
            ]
    common, mixed, keys = {}, [], set(FIELDS)
    for r in records:
        keys.update(r["tags"])
    for key in sorted(keys):
        first = records[0]["tags"].get(key, []) if records else []
        if all(r["tags"].get(key, []) == first for r in records):
            common[key] = first
        else:
            mixed.append(key)
    return dict(
        paths=[r["path"] for r in records],
        tags=common,
        mixed=mixed,
        fields=sorted(keys),
        first=records[0] if records else None,
    )


def facets(d):
    field = d["field"]
    offset = max(0, int(d.get("offset", 0)))
    query = d.get("query") or {}
    # The current category must remain navigable when its filter is selected.
    query = dict(
        query,
        filters={
            k: v
            for k, v in query.get("filters", {}).items()
            if k != field and not (field == "path" and k == "folder")
        },
    )
    where, args = library_query(query)
    with db() as c:
        if field == "path":
            parent = d.get("parent", "").rstrip("/")
            folders = set()
            for r in c.execute("SELECT path,root FROM tracks WHERE " + where, args):
                if not parent:
                    folders.add(r["root"])
                elif r["path"].startswith(parent + "/"):
                    tail = r["path"][len(parent) + 1 :]
                    if "/" in tail:
                        folders.add(parent + "/" + tail.split("/", 1)[0])
            values = sorted(folders)
        elif field == "year":
            values = [
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT substr(json_extract(tags,'$.date[0]'),1,4) AS year FROM tracks WHERE "
                    + where
                    + " AND year IS NOT NULL AND year<>'' ORDER BY year",
                    args,
                )
            ]
        elif field in ("artist", "album", "genre", "date"):
            values = [
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT value FROM tracks,json_each(tracks.tags,?) WHERE "
                    + where
                    + " ORDER BY value",
                    ["$." + field, *args],
                )
            ]
        else:
            raise ValueError("Invalid browse category")
    needle = str(d.get("search", "")).casefold()
    values = [v for v in values if needle in str(v).casefold()]
    return dict(
        values=values[offset : offset + 100],
        total=len(values),
        more=offset + 100 < len(values),
    )


def track(path):
    with db() as c:
        r = c.execute("SELECT * FROM tracks WHERE path=?", (path,)).fetchone()
    if not r:
        raise ValueError("Scan this file first")
    p = Path(path)
    if not p.is_file() or p.is_symlink() or stamp(p) != r["stamp"]:
        raise ValueError("File unavailable or externally changed. Rescan first.")
    return dict(r, tags=json.loads(r["tags"]))


def plan(d):
    changes = d.get("changes", {})
    per_file = d.get("perFile", {})
    if any(
        not isinstance(v, list) or not all(isinstance(x, str) for x in v)
        for group in [changes, *per_file.values()]
        for v in group.values()
    ):
        raise ValueError("Tags must be lists of text values")
    import music_art, music_sidecars, music_lyrics

    locked = set(settings().get("locks", []))
    if "lyrics" in locked:
        locked.update(("syncedlyrics", "instrumental"))
    art_locked = bool(locked & {"artwork", "pictures", "art"})
    art_cache = {}
    sidecar_targets = {}

    import music_organise, music_storage, music_state

    organisation = music_organise.options(d)
    if d.get("draftKey"):
        music_state.validate_draft(d["draftKey"], d.get("draftRevision"))
    guards = {}
    reserved = set()
    skipped = []
    rows = []
    base_changes = changes
    for r in indexed_rows(d["paths"]):
        changes = {
            **music_organise.extracted(r["path"], organisation),
            **base_changes,
            **per_file.get(r["path"], {}),
        }
        path = r["path"]
        source = Path(path)
        if not source.is_file() or source.is_symlink() or stamp(source) != r["stamp"]:
            raise ValueError("File unavailable or externally changed. Rescan first.")
        if changes.get("syncedlyrics") and "syncedlyrics" not in locked:
            music_lyrics.validate("\n".join(changes["syncedlyrics"]))
        after = {**r["tags"], **{k: v for k, v in changes.items() if k not in locked}}
        dest = Path(path)
        if r["root"] not in guards:
            guards[r["root"]] = music_storage.root_guard(r["root"])
        target_root = Path(r["root"])
        fallbacks = []
        if organisation.get("template"):
            dest, target_root, fallbacks, skip = music_organise.target(
                r, after, organisation, reserved
            )
            if skip:
                skipped.append(
                    dict(
                        path=path,
                        dest=str(dest),
                        status="skipped",
                        reason="Filename collision",
                    )
                )
                continue
        elif str(dest).casefold() in reserved:
            raise ValueError("Batch filename collision")
        else:
            reserved.add(str(dest).casefold())
        if str(target_root) not in guards:
            guards[str(target_root)] = music_storage.root_guard(target_root)
        rows.append(
            dict(
                path=path,
                dest=str(dest),
                stamp=r["stamp"],
                before=r["tags"],
                changes={k: v for k, v in changes.items() if k not in locked},
                hash=r["hash"],
                sourceRoot=r["root"],
                destRoot=str(target_root),
                sourceGuard=guards[r["root"]],
                destGuard=guards[str(target_root)],
                fallbacks=fallbacks,
                draftKey=d.get("draftKey"),
                draftRevision=d.get("draftRevision"),
            )
        )
    for row in rows:
        p = Path(row["path"])
        dest = Path(row["dest"])
        if p != dest and organisation.get("moveSidecars", True):
            for extension in (".lrc", ".txt"):
                companion = p.with_suffix(extension)
                target = dest.with_suffix(extension)
                if companion.is_symlink():
                    raise ValueError("Companion sidecar is a symlink")
                if companion.is_file():
                    if (
                        target.exists()
                        or target.is_symlink()
                        or str(target).casefold() in reserved
                    ):
                        raise ValueError("Companion sidecar collision: " + str(target))
                    reserved.add(str(target).casefold())
                    row.setdefault("companions", []).append(
                        dict(
                            path=str(companion),
                            dest=str(target),
                            before=filehash(companion),
                            stamp=stamp(companion),
                        )
                    )
    for row in rows:
        native = (
            d.get("perFileNative", {}).get(row["path"], d.get("nativeLyrics")) or {}
        )
        native = {
            key: value
            for key, value in native.items()
            if ("lyrics" if key == "plain" else "syncedlyrics") not in locked
        }
        if native:
            row["nativeLyrics"] = music_lyrics.validate_native(row["path"], native)
        request = d.get("perFileArt", {}).get(row["path"], d.get("art"))
        specs = list(d.get("sidecars", {}).get(row["path"], []))
        specs = [
            spec
            for spec in specs
            if not (
                spec.get("kind", "artwork" if spec.get("asset") else "lyrics")
                == "lyrics"
                and locked & {"lyrics", "syncedlyrics"}
            )
            and not (
                spec.get("kind", "artwork" if spec.get("asset") else "lyrics")
                == "artwork"
                and art_locked
            )
        ]
        if request and not art_locked:
            cache_key = json.dumps(request, sort_keys=True)
            if cache_key not in art_cache:
                art_cache[cache_key] = music_art.normalise(request)
            row["art"] = art_cache[cache_key]
            resolved = music_art.resolve(music_art.pictures(row["path"]), row["art"])
            if Path(row["path"]).suffix.lower() == ".m4a" and any(
                pic["type"] != 3 for pic in resolved
            ):
                raise ValueError(
                    "M4A cannot store picture type labels; choose Front cover or edit individual cover images"
                )
            if Path(row["path"]).suffix.lower() == ".m4a" and any(
                pic["mime"] not in ("image/jpeg", "image/png") for pic in resolved
            ):
                raise ValueError(
                    "M4A embeds JPEG/PNG only; convert the preview before staging"
                )
            if request.get("folder"):
                if not resolved:
                    raise ValueError("No artwork to export")
                specs.append(
                    dict(
                        name=request["folder"],
                        asset=music_art.store(resolved[-1]["data"])["asset"],
                        kind="artwork",
                    )
                )
        for spec in music_sidecars.plan(row["dest"], specs):
            previous = sidecar_targets.get(spec["path"])
            if previous:
                if previous["after"] != spec["after"]:
                    raise ValueError(
                        "Conflicting batch sidecar contents: " + spec["path"]
                    )
                row.setdefault("sharedSidecars", []).append(spec["path"])
            else:
                sidecar_targets[spec["path"]] = spec
                row.setdefault("sidecars", []).append(spec)
    key = uuid.uuid4().hex
    with db() as c:
        c.execute("INSERT INTO plans VALUES (?,?)", (key, json.dumps(rows)))
        c.execute(
            "INSERT OR REPLACE INTO object_times VALUES (?,?,?)",
            ("plan", key, time.time()),
        )
    summary = []
    for row in rows:
        item = dict(row)
        if item.get("art"):
            item["art"] = dict(item["art"])
            item["art"]["assets"] = [
                dict(asset=op["asset"], **music_art.info(music_art.asset(op["asset"])))
                for op in item["art"].get("operations", [])
                if op.get("asset")
            ]
        summary.append(item)
    return dict(id=key, rows=summary, skipped=skipped)


def save_tags(p, changes):
    import mutagen
    import music_tags

    for key, values in changes.items():
        f = mutagen.File(p, easy=True)
        if f.tags is None:
            f.add_tags()
        from mutagen.id3 import ID3
        from mutagen.apev2 import APEv2

        if isinstance(f.tags, ID3):
            music_tags.write_raw_id3(f, {key: values})
            continue
        if isinstance(f.tags, APEv2):
            music_tags.write_ape(f, {key: values})
            continue
        try:
            if values:
                f[key] = values
            else:
                del f[key]
            f.save()
        except (KeyError, ValueError):
            raw = mutagen.File(p)
            music_tags.write(raw, mutagen.File(p, easy=True), {key: values}).save()


def exclusive(fn):
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with (home() / "write.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            return fn(*args, **kwargs)

    return wrapped


@exclusive
def execute(key):
    import music_recovery

    return music_recovery.execute(key)


@exclusive
def undo(key):
    with db() as c:
        row = c.execute("SELECT record FROM transactions WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Restoration record unavailable")
    record = json.loads(row[0])
    if record.get("version") == 2:
        import music_recovery

        return music_recovery.restore(key)
    # The legacy function acquires the same lock; avoid a second flock.
    return _legacy_undo.__wrapped__(key)


@exclusive
def _legacy_undo(key):
    with db() as c:
        r = json.loads(
            c.execute("SELECT record FROM transactions WHERE id=?", (key,)).fetchone()[
                0
            ]
        )
    p = Path(r["path"])
    dest = Path(r["dest"])
    backup = Path(r["backup"])
    import music_sidecars

    music_sidecars.check_undo(r.get("sidecars", []))
    if p.is_symlink() or dest.is_symlink():
        raise ValueError("External symlink prevents automatic restoration")
    if r["status"] == "restored":
        raise ValueError("Already restored")
    if dest.exists() and filehash(dest) not in (r.get("after"), r["before"]):
        raise ValueError("External changes prevent automatic restoration")
    if dest != p and p.exists():
        if filehash(p) == r["before"]:
            # A move may have stopped after copying the destination but before
            # unlinking the intact original. Only remove our verified copy.
            if dest.exists():
                if filehash(dest) != r.get("after"):
                    raise ValueError("External changes prevent automatic restoration")
                dest.unlink()
            music_sidecars.undo(r.get("sidecars", []))
            r["status"] = "restored"
            with db() as c:
                c.execute(
                    "UPDATE transactions SET record=? WHERE id=?", (json.dumps(r), key)
                )
            return dict(message="Original is already intact.")
        raise ValueError("Original name is occupied")
    fd, tmp = tempfile.mkstemp(prefix=".media-tools-restore-", dir=p.parent)
    os.close(fd)
    try:
        shutil.copy2(backup, tmp)
        if filehash(Path(tmp)) != r["before"]:
            raise ValueError("Backup damaged")
        os.replace(tmp, p)
        if dest != p:
            dest.unlink(missing_ok=True)
    finally:
        Path(tmp).unlink(missing_ok=True)
    music_sidecars.undo(r.get("sidecars", []))
    side = r.get("sidecar")
    if (
        side
        and Path(side["path"]).exists()
        and filehash(Path(side["path"])) == side["hash"]
    ):
        Path(side["path"]).unlink()
    r["status"] = "restored"
    with db() as c:
        c.execute("UPDATE transactions SET record=? WHERE id=?", (json.dumps(r), key))
    return dict(message="Original restored. Rescan to refresh.")


@exclusive
def retention(d):
    days = int(settings().get("retentionDays") or 0)
    if days <= 0:
        return dict(rows=[])
    cutoff = time.time() - days * 86400
    with db() as c:
        rows = [
            dict(id=r["id"], **json.loads(r["record"]))
            for r in c.execute("SELECT * FROM transactions")
        ]
    expired = [
        r
        for r in rows
        if r["status"] in ("completed", "restored")
        and r["time"] < cutoff
        and Path(r["backup"]).is_file()
    ]
    if d.get("confirm"):
        allowed = set(d.get("ids", []))
        for r in expired:
            if r["id"] in allowed:
                Path(r["backup"]).unlink()
                for side in r.get("sidecars", []) + r.get("companions", []):
                    if side.get("backup"):
                        Path(side["backup"]).unlink(missing_ok=True)
                r["backupExpired"] = True
                with db() as c:
                    c.execute(
                        "UPDATE transactions SET record=? WHERE id=?",
                        (
                            json.dumps({k: v for k, v in r.items() if k != "id"}),
                            r["id"],
                        ),
                    )
    return dict(rows=expired)


def api(d):
    a = d["action"]
    if a == "settings":
        import music_state

        return music_state.public(settings(d.get("values")))
    if a in (
        "draft_load",
        "draft_save",
        "draft_delete",
        "draft_list",
        "draft_rebase",
        "draft_undo",
        "draft_redo",
        "settings_import",
        "settings_export",
        "preview_cleanup",
    ):
        import music_state

        return music_state.api(d)
    if a in ("organisation_presets", "empty_directories"):
        import music_organise

        return (
            music_organise.preset(d)
            if a == "organisation_presets"
            else music_organise.empty_directories(d)
        )
    if a == "recovery_list":
        import music_recovery

        return music_recovery.inspect(d)
    if a == "storage_register":
        import music_storage

        path = str(Path(d["path"]).expanduser().absolute())
        if path not in settings().get("roots", []) and path != settings().get("backup"):
            raise ValueError("Choose a configured library/backup root")
        if d.get("confirm") is not True:
            raise ValueError("Confirm the current storage identity first")
        identity = music_storage.identity(path)
        with db() as c:
            c.execute(
                "INSERT OR REPLACE INTO storage_roots VALUES (?,?)",
                (path, json.dumps(identity)),
            )
            c.execute(
                "UPDATE roots SET device=? WHERE path=?", (identity["device"], path)
            )
        return dict(
            message="Storage identity registered. Rescan before creating new plans."
        )

    if a == "list":
        return listing(d)
    if a in ("align", "reassign", "match_plan"):
        import music_match

        return {
            "align": music_match.align,
            "reassign": music_match.reassign,
            "match_plan": music_match.plan,
        }[a](d)
    if a in (
        "enrich_stage",
        "album_selection",
        "art_project",
        "art_inventory",
        "art_prepare",
        "art_asset",
        "art_import_url",
        "lyrics_read",
        "lyrics_parse",
        "enrich_plan",
        "enrichment_report",
        "enrichment_reports",
    ):
        import music_enrich

        return music_enrich.api(d)
    if a == "albums":
        return albums(d)
    if a == "selection":
        return selection(d)
    if a == "facets":
        return facets(d)
    if a == "plan":
        return plan(d)
    if a == "undo":
        return undo(d["id"])
    if a == "covers":
        import music_art

        return dict(
            images=music_art.view(track(d["path"])["path"], d.get("thumbnail", False))
        )
    if a == "retention":
        return retention(d)
    if a == "history":
        with db() as c:
            return dict(
                rows=[
                    dict(id=r["id"], **json.loads(r["record"]))
                    for r in c.execute("SELECT * FROM transactions ORDER BY rowid DESC")
                ]
            )
    raise ValueError("Invalid library request")
