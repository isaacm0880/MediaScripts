"""Validated preferences, private persistent drafts and referenced-asset maintenance."""

import copy
import json
from pathlib import Path
import re
import time
import zlib

DEFAULTS = dict(
    roots=[],
    locks=[],
    countries=[],
    languages=[],
    providerPriorities=[
        "musicbrainz",
        "acoustid",
        "coverartarchive",
        "commons",
        "lrclib",
    ],
    artworkDefaults=dict(width=0, format="original", quality=None),
    backup="",
    retentionDays=0,
    scanMinutes=0,
    scanOnStart=False,
    scanExclude=[],
    scanExtensions=[],
    previewDays=7,
    draftHistoryLimit=100,
    organisationPresets=[],
)
SAFE = set(DEFAULTS) | {
    "columns",
    "widths",
    "sort",
    "desc",
    "libraryView",
    "templates",
    "resolution",
    "lyricsShortcut",
}
SECRET = re.compile(
    r"(?i)(password|secret|credential|token|api.?key|authorization|cookie)"
)
PROVIDERS = set(DEFAULTS["providerPriorities"])


def sanitized(value):
    if isinstance(value, dict):
        return {k: sanitized(v) for k, v in value.items() if not SECRET.search(str(k))}
    if isinstance(value, list):
        return [sanitized(v) for v in value]
    return value


def public(values):
    return sanitized({k: v for k, v in values.items() if k in SAFE})


def validate(values):
    if not isinstance(values, dict):
        raise ValueError("Settings must be an object")
    if any(SECRET.search(k) for k in values) or sanitized(values) != values:
        raise ValueError(
            "Keep service credentials in the server environment, not settings"
        )
    for key in (
        "roots",
        "locks",
        "countries",
        "languages",
        "providerPriorities",
        "scanExclude",
        "scanExtensions",
    ):
        if key in values and (
            not isinstance(values[key], list)
            or any(not isinstance(v, str) for v in values[key])
        ):
            raise ValueError(key + " must be a list of text values")
    for path in values.get("roots", []):
        if (
            not Path(path).expanduser().is_absolute()
            or "://" in path
            or "\x00" in path
            or "@" in path
        ):
            raise ValueError(
                "Library roots must be absolute mounted filesystem paths without credentials"
            )
    if "scanExtensions" in values:
        import music

        if {
            "." + x.lower().lstrip(".") for x in values["scanExtensions"]
        } - music.EXTENSIONS:
            raise ValueError("Unsupported scan extension")
    if "providerPriorities" in values:
        if (
            len(set(values["providerPriorities"])) != len(values["providerPriorities"])
            or set(values["providerPriorities"]) - PROVIDERS
        ):
            raise ValueError("Unknown or repeated metadata provider")
    for key, maximum in [
        ("retentionDays", 36500),
        ("scanMinutes", 525600),
        ("previewDays", 3650),
        ("draftHistoryLimit", 200),
    ]:
        if key in values:
            try:
                number = float(values[key] or 0)
            except (TypeError, ValueError):
                raise ValueError("Invalid " + key) from None
            if (
                not 0 <= number <= maximum
                or key in ("previewDays", "draftHistoryLimit")
                and number < 1
            ):
                raise ValueError("Invalid " + key)
    if values.get("backup"):
        from music_storage import root_guard

        root_guard(Path(values["backup"]).expanduser().absolute())
    if "artworkDefaults" in values:
        v = values["artworkDefaults"]
        if (
            not isinstance(v, dict)
            or v.get("format", "original") not in ("original", "jpeg", "png", "webp")
            or not 0 <= int(v.get("width") or 0) <= 12000
            or v.get("quality") not in (None, "")
            and not 1 <= int(v["quality"]) <= 100
        ):
            raise ValueError("Invalid artwork preferences")


def load(key):
    import music

    with music.db() as c:
        row = c.execute(
            "SELECT record,updated FROM drafts WHERE key=?", (key,)
        ).fetchone()
    if not row:
        return dict(
            key=key, value=None, history=[], future=[], base={}, revision=0, stale=[]
        )
    document = json.loads(zlib.decompress(row["record"]))
    stale, missing = [], []
    with music.db() as c:
        for path, stamp in document.get("base", {}).items():
            current = c.execute(
                "SELECT stamp FROM tracks WHERE path=?", (path,)
            ).fetchone()
            if not current:
                missing.append(path)
            if not current or current[0] != stamp:
                stale.append(path)
    return dict(document, key=key, updated=row["updated"], stale=stale, missing=missing)


def draft(d):
    import music

    key = str(d.get("key", "metadata"))
    if len(key) > 8192:
        raise ValueError("Draft key too long")
    current = load(key)
    action = d["action"]
    limit = int(music.settings().get("draftHistoryLimit") or 100)
    if action == "draft_load":
        return current
    if action == "draft_delete":
        with music.db() as c:
            c.execute("DELETE FROM drafts WHERE key=?", (key,))
        return dict(message="Draft removed")
    if action == "draft_rebase":
        if d.get("confirm") is not True:
            raise ValueError("Confirm rebasing proposed edits onto current files first")
        value = current["value"]
    elif action in ("draft_undo", "draft_redo"):
        source = "history" if action == "draft_undo" else "future"
        target = "future" if action == "draft_undo" else "history"
        if not current[source]:
            return current
        current[target].append(current["value"])
        value = current[source].pop()
    elif action == "draft_save":
        value = d.get("value")
        if len(json.dumps(value).encode()) > 16 * 1024 * 1024:
            raise ValueError("Draft exceeds 16 MiB")
        if value == current["value"] and (
            "history" not in d
            or (
                d["history"][-limit:] == current["history"]
                and d.get("future", [])[-limit:] == current["future"]
            )
        ):
            return current
        if "history" in d:
            current["history"] = d["history"][-limit:]
            current["future"] = d.get("future", [])[-limit:]
        else:
            if current["value"] is not None:
                current["history"].append(current["value"])
            current["history"] = current["history"][-limit:]
            current["future"] = []
    else:
        raise ValueError("Invalid draft action")
    paths = value.get("paths", []) if isinstance(value, dict) else []
    if isinstance(value, dict) and value.get("path"):
        paths = [value["path"]]
    if action == "draft_rebase" or set(paths) != set(current.get("base", {})):
        current["base"] = {r["path"]: r["stamp"] for r in music.indexed_rows(paths)}
    if action == "draft_rebase" and isinstance(value, dict):
        for item in value.get("items", []):
            if item.get("path") in current["base"]:
                item["stamp"] = current["base"][item["path"]]
    current.update(value=value, revision=current["revision"] + 1)
    stored = {k: v for k, v in current.items() if k not in ("key", "updated", "stale")}
    with music.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO drafts VALUES (?,?,?)",
            (
                key,
                zlib.compress(json.dumps(stored, ensure_ascii=False).encode()),
                time.time(),
            ),
        )
    return load(key)


def validate_draft(key, revision=None, paths=None):
    current = load(key)
    if current["value"] is None:
        raise ValueError("Draft is unavailable")
    if revision is not None and current["revision"] != revision:
        raise ValueError("Draft changed; review it again")
    if set(current["stale"]) & set(paths if paths is not None else current["base"]):
        raise ValueError(
            "Draft sources changed. Inspect current tags and explicitly rebase in Draft recovery before reviewing."
        )
    return current


def refs(value):
    found = set()
    if isinstance(value, dict):
        if isinstance(value.get("asset"), str) and re.fullmatch(
            "[a-f0-9]{64}", value["asset"]
        ):
            found.add(value["asset"])
        for v in value.values():
            found.update(refs(v))
    elif isinstance(value, list):
        for v in value:
            found.update(refs(v))
    return found


def _maintenance(active=()):
    import music

    now = time.time()
    cutoff = now - float(music.settings().get("previewDays") or 7) * 86400
    pinned = set()
    removed = 0
    with music.db() as c:
        for key in active:
            c.execute(
                "INSERT OR REPLACE INTO object_times VALUES (?,?,?)", ("plan", key, now)
            )
        for row in c.execute("SELECT key,record FROM drafts"):
            pinned.update(refs(json.loads(zlib.decompress(row["record"]))))
        for row in c.execute("SELECT record FROM transactions"):
            value = json.loads(row[0])
            if value.get("status") not in ("completed", "restored"):
                pinned.update(refs(value))
        plans = c.execute(
            "SELECT plans.id,plans.record,object_times.created FROM plans LEFT JOIN object_times ON object_times.kind='plan' AND object_times.id=plans.id"
        ).fetchall()
        for row in plans:
            if row["created"] is None:
                c.execute(
                    "INSERT OR IGNORE INTO object_times VALUES (?,?,?)",
                    ("plan", row["id"], now),
                )
                pinned.update(refs(json.loads(row["record"])))
            elif row["created"] >= cutoff or row["id"] in active:
                pinned.update(refs(json.loads(row["record"])))
            else:
                c.execute("DELETE FROM plans WHERE id=?", (row["id"],))
                c.execute(
                    "DELETE FROM object_times WHERE kind='plan' AND id=?", (row["id"],)
                )
    for folder, age in [
        ("art-assets", cutoff),
        ("image-cache", now - 7 * 86400),
        ("cache", now - 7 * 86400),
    ]:
        root = music.home() / folder
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if (
                path.is_symlink()
                or not path.is_file()
                or not re.fullmatch("[a-f0-9]{64}", path.name)
            ):
                continue
            if path.stat().st_mtime < age and (
                folder != "art-assets" or path.name not in pinned
            ):
                path.unlink()
                removed += 1
    return dict(
        message=f"Removed {removed} expired unreferenced preview/cache files.",
        removed=removed,
        pinned=len(pinned),
    )


def maintenance(active=()):
    import music, fcntl

    with (music.home() / "write.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return _maintenance(active)


def api(d):
    import music

    action = d["action"]
    if action.startswith("draft_"):
        if action == "draft_list":
            with music.db() as c:
                keys = [
                    r[0]
                    for r in c.execute("SELECT key FROM drafts ORDER BY updated DESC")
                ]
            return dict(
                rows=[
                    {
                        k: v
                        for k, v in load(key).items()
                        if k in ("key", "updated", "revision", "stale", "value")
                    }
                    for key in keys
                ]
            )
        return draft(d)
    if action == "settings_export":
        return dict(
            schema="MediaScripts Music preferences",
            version=1,
            settings=public(music.settings()),
        )
    if action == "settings_import":
        package = d["package"]
        if (
            package.get("schema") != "MediaScripts Music preferences"
            or package.get("version") != 1
        ):
            raise ValueError("Unsupported settings file")
        values = package.get("settings", {})
        if set(values) - SAFE:
            raise ValueError("Settings file contains unsupported or sensitive fields")
        validate(values)
        if d.get("confirm") is not True:
            return dict(settings=public(values))
        return public(music.settings(values))
    if action == "preview_cleanup":
        return maintenance()
    raise ValueError("Unknown state operation")


def advance_draft(key, revision, path, stamp):
    """Advance only a still-identical draft after its own reviewed write/undo."""
    import music

    if not key:
        return
    with music.db() as c:
        row = c.execute("SELECT record FROM drafts WHERE key=?", (key,)).fetchone()
        if not row:
            return
        value = json.loads(zlib.decompress(row[0]))
        if value["revision"] != revision or path not in value.get("base", {}):
            return
        value["base"][path] = stamp
        c.execute(
            "UPDATE drafts SET record=?,updated=? WHERE key=? AND record=?",
            (
                zlib.compress(json.dumps(value, ensure_ascii=False).encode()),
                time.time(),
                key,
                row[0],
            ),
        )
