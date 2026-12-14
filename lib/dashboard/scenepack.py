"""Persistent, non-destructive frame-indexed scene projects. All long work is queued."""

import array
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess as sp
import time
import uuid

import video_common as media


def home():
    path = (
        Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        / "media-tools/scenepack"
    )
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def db():
    c = sqlite3.connect(home() / "projects.sqlite", timeout=30, factory=Connection)
    c.execute(
        "CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,document TEXT,updated REAL)"
    )
    return c


def directory(key):
    if not re.fullmatch(r"[a-f0-9]{32}", str(key)):
        raise ValueError("Invalid project")
    path = home() / key
    path.mkdir(exist_ok=True)
    return path


def load(key):
    with db() as c:
        row = c.execute("SELECT document FROM projects WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Project unavailable")
    return json.loads(row[0])


def save(document):
    with db() as c:
        c.execute(
            "INSERT OR REPLACE INTO projects VALUES (?,?,?)",
            (document["id"], json.dumps(document), time.time()),
        )


def lock(key):
    handle = (directory(key) / "edit.lock").open("a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def create(path, name=None):
    meta = media.probe(path)
    key = uuid.uuid4().hex
    doc = dict(
        id=key,
        name=media.safe_name(name or Path(meta["path"]).stem),
        meta=meta,
        revision=0,
        state=dict(cuts=[], selected=[], characters=[], observations=[], regions=[]),
        history=[],
        future=[],
    )
    save(doc)
    return public(doc)


def frames(key):
    path = directory(key) / "frames.sqlite"
    if not path.is_file():
        raise ValueError("Queue preview preparation first")
    c = sqlite3.connect(path, factory=Connection)
    c.row_factory = sqlite3.Row
    return c


def at(doc, frame):
    frame = int(frame)
    count = doc["meta"]["frameCount"]
    if not 0 <= frame <= count:
        raise ValueError("Frame outside source")
    if frame == count:
        return doc["meta"]["timelineDuration"]
    with frames(doc["id"]) as c:
        row = c.execute("SELECT t FROM frames WHERE n=?", (frame,)).fetchone()
    return row[0]


def nearest(doc, seconds):
    with frames(doc["id"]) as c:
        rows = c.execute(
            "SELECT n,t FROM frames WHERE t<=? ORDER BY t DESC LIMIT 1",
            (float(seconds),),
        ).fetchall()
    return rows[0]["n"] if rows else 0


def times(doc, numbers):
    count = doc["meta"]["frameCount"]
    with frames(doc["id"]) as c:
        result = {
            r["n"]: r["t"]
            for r in c.execute(
                "SELECT n,t FROM frames WHERE n IN (SELECT value FROM json_each(?))",
                (json.dumps(list(numbers)),),
            )
        }
    result[count] = doc["meta"]["timelineDuration"]
    return result


def clips(doc):
    count = doc["meta"].get("frameCount")
    if not count:
        return []
    edges = (
        [0]
        + sorted(
            {
                c["frame"]
                for c in doc["state"]["cuts"]
                if c["status"] == "accepted" and 0 < c["frame"] < count
            }
        )
        + [count]
    )
    timestamps = times(doc, edges)
    result = []
    for start, end in zip(edges, edges[1:]):
        observations = [
            o
            for o in doc["state"].get("observations", [])
            if o.get("character")
            and o.get("scope", [o["frame"], o["frame"] + 1])[0] < end
            and o.get("scope", [o["frame"], o["frame"] + 1])[1] > start
        ]
        names = sorted({o["character"] for o in observations})
        from collections import Counter
        from itertools import groupby

        events = []
        for observation in observations:
            a, b = observation.get(
                "scope", [observation["frame"], observation["frame"] + 1]
            )
            events.extend(
                [
                    (max(start, a), 1, observation["character"]),
                    (min(end, b), -1, observation["character"]),
                ]
            )
        active = Counter()
        together = set()
        for frame, changes in groupby(sorted(events), key=lambda event: event[0]):
            for _, delta, character in changes:
                active[character] += delta
            group = tuple(sorted(k for k, v in active.items() if v > 0))
            if len(group) > 1:
                together.add(group)
        coappearances = [list(group) for group in sorted(together)]
        key = f"{start}:{end}"
        result.append(
            dict(
                id=key,
                startFrame=start,
                endFrame=end,
                start=timestamps[start],
                end=timestamps[end],
                characters=names,
                coappearances=coappearances,
                primary=next(
                    (
                        o["character"]
                        for o in doc["state"].get("observations", [])
                        if start <= o["frame"] < end
                        and o.get("primary")
                        and o.get("character") in names
                    ),
                    names[0] if names else None,
                ),
                selected=key in doc["state"]["selected"],
            )
        )
    return result


def public(doc):
    result = {k: v for k, v in doc.items() if k not in ("history", "future")}
    if doc["meta"].get("frameCount"):
        timestamps = times(doc, [c["frame"] for c in doc["state"]["cuts"]])
        result["state"] = dict(
            doc["state"],
            cuts=[dict(c, time=timestamps[c["frame"]]) for c in doc["state"]["cuts"]],
        )
    return result | dict(
        previewAvailable=(directory(doc["id"]) / "proxy.mp4").is_file()
        and (directory(doc["id"]) / "wave.json").is_file(),
        clips=clips(doc),
        canUndo=bool(doc["history"]),
        canRedo=bool(doc["future"]),
    )


def commit(doc, state):
    if state == doc["state"]:
        return public(doc)
    doc["history"].append(doc["state"])
    doc["history"] = doc["history"][-100:]
    doc["future"] = []
    doc["state"] = state
    doc["revision"] += 1
    save(doc)
    return public(doc)


def edit(d):
    with lock(d["id"]):
        doc = load(d["id"])
        if doc["revision"] != int(d["revision"]):
            raise ValueError("Project changed; refresh before editing")
        media.unchanged(doc["meta"])
        action = d["operation"]
        if action in ("undo", "redo"):
            source, target = (
                ("history", "future") if action == "undo" else ("future", "history")
            )
            if doc[source]:
                doc[target].append(doc["state"])
                doc["state"] = doc[source].pop()
                doc["revision"] += 1
                save(doc)
            return public(doc)
        state = copy.deepcopy(doc["state"])
        if action == "cut":
            frame = int(d["frame"])
            if not 0 < frame < doc["meta"]["frameCount"]:
                raise ValueError("Cuts must be between source frames")
            existing = next((c for c in state["cuts"] if c["id"] == d.get("cut")), None)
            if existing:
                if any(
                    c["frame"] == frame
                    and c["id"] != existing["id"]
                    and c["status"] != "rejected"
                    for c in state["cuts"]
                ):
                    raise ValueError("Boundary already exists")
                existing.update(
                    frame=frame, status=d.get("status", existing["status"]), edited=True
                )
            else:
                if any(
                    c["frame"] == frame and c["status"] != "rejected"
                    for c in state["cuts"]
                ):
                    raise ValueError("Boundary already exists")
                state["cuts"].append(
                    dict(
                        id=uuid.uuid4().hex,
                        frame=frame,
                        status="accepted",
                        kind="manual",
                        edited=True,
                    )
                )
            if any(
                c["status"] not in ("accepted", "suggested", "rejected")
                for c in state["cuts"]
            ):
                raise ValueError("Invalid cut status")
            state["cuts"].sort(key=lambda c: c["frame"])
            state["selected"] = []
        elif action == "remove_cut":
            # Rejected detections are retained as tombstones so reanalysis preserves review.
            for cut in state["cuts"]:
                if cut["id"] == d["cut"]:
                    cut.update(status="rejected", edited=True)
            state["selected"] = []
        elif action == "select":
            allowed = {c["id"] for c in clips(doc)}
            if set(d["selected"]) - allowed:
                raise ValueError("Unknown clip selection")
            state["selected"] = list(dict.fromkeys(d["selected"]))
        elif action == "region":
            start, end = int(d["start"]), int(d["end"])
            if not 0 <= start < end <= doc["meta"]["frameCount"]:
                raise ValueError("Invalid region")
            state["regions"].append(dict(start=start, end=end))
        elif action.startswith("character") or action == "assign":
            import scene_characters

            scene_characters.edit(doc, state, d)
        else:
            raise ValueError("Unknown project operation")
        return commit(doc, state)


def index_source(doc, work):
    file = work / "frames.sqlite"
    c = sqlite3.connect(file)
    c.execute("CREATE TABLE frames(n INTEGER PRIMARY KEY,t REAL,k INTEGER,d REAL)")
    first = None
    last = 0.0
    duration = 0.0
    count = 0
    delta = 0.0
    args = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        str(doc["meta"]["video"]["index"]),
        "-show_frames",
        "-show_entries",
        "frame=best_effort_timestamp_time,key_frame,duration_time,pkt_duration_time",
        "-of",
        "compact=p=0",
        doc["meta"]["path"],
    ]
    with sp.Popen(args, stdout=sp.PIPE, stderr=sp.DEVNULL, text=True) as proc:
        for line in proc.stdout:
            values = dict(
                field.split("=", 1) for field in line.strip().split("|") if "=" in field
            )
            if "best_effort_timestamp_time" not in values:
                continue
            pts = float(values["best_effort_timestamp_time"])
            first = pts if first is None else first
            current = pts - first
            if count and current <= last:
                raise ValueError(
                    "Nonmonotonic frame timestamps; remux/repair source before editing"
                )
            delta = current - last if current > last else delta
            duration = float(
                values.get("duration_time") or values.get("pkt_duration_time") or 0
            )
            c.execute(
                "INSERT INTO frames VALUES (?,?,?,?)",
                (count, current, int(values.get("key_frame", 0)), duration),
            )
            last = current
            count += 1
        if proc.wait():
            raise ValueError("Frame indexing failed")
    if not count:
        raise ValueError("No decoded frames")
    c.execute("CREATE INDEX frame_time ON frames(t)")
    c.commit()
    c.close()
    media.unchanged(doc["meta"])
    return dict(
        frameCount=count,
        timelineDuration=last + (duration or delta or 0.04),
        firstPTS=first,
    )


def prepare(d, work, report=lambda p: None):
    doc = load(d["id"])
    media.unchanged(doc["meta"])
    cache = directory(doc["id"])
    info = index_source(doc, work)
    report(20)
    src = doc["meta"]["path"]
    audio = int(d.get("audio", 0))
    count = len([s for s in doc["meta"]["streams"] if s["codec_type"] == "audio"])
    if count and not 0 <= audio < count:
        raise ValueError("Preview audio track is absent")
    proxy = work / "proxy.mp4"
    offset = info["firstPTS"] - float(doc["meta"]["format"].get("start_time", 0))
    media.run(
        media.ffmpeg(
            [
                "-ss",
                str(offset),
                "-i",
                src,
                "-t",
                str(info["timelineDuration"]),
                "-map",
                "0:V:0",
                *(["-map", f"0:a:{audio}"] if count else []),
                "-vf",
                "scale=w='min(960,iw)':h=-2",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "26",
                "-pix_fmt",
                "yuv420p",
                "-fps_mode",
                "vfr",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-movflags",
                "+faststart",
                proxy,
            ]
        )
    )
    report(65)
    peaks = []
    if count:
        # At most 6000 peaks regardless of movie length; PCM streams through a pipe.
        window = max(1, int(info["timelineDuration"] * 1000 / 6000))
        with sp.Popen(
            media.ffmpeg(
                [
                    "-ss",
                    str(offset),
                    "-i",
                    src,
                    "-t",
                    str(info["timelineDuration"]),
                    "-map",
                    f"0:a:{audio}",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "1000",
                    "-f",
                    "s16le",
                    "-",
                ]
            ),
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
        ) as proc:
            while raw := proc.stdout.read(window * 2):
                samples = array.array("h", raw)
                peaks.append(max((abs(n) for n in samples), default=0) / 32768)
            if proc.wait():
                raise ValueError("Waveform decoding failed")
    thumbs = work / "thumbs"
    thumbs.mkdir()
    interval = max(info["timelineDuration"] / 80, 0.2)
    media.run(
        media.ffmpeg(
            [
                "-i",
                src,
                "-vf",
                f"fps=1/{interval},scale=160:-2",
                "-frames:v",
                "80",
                thumbs / "%04d.jpg",
            ]
        )
    )
    media.unchanged(doc["meta"])
    # Cache names are stable only after complete generation. No half-built state on cancellation.
    with lock(doc["id"]):
        current = load(doc["id"])
        for name in ("frames.sqlite", "proxy.mp4"):
            (work / name).replace(cache / name)
        shutil.rmtree(cache / "thumbs", ignore_errors=True)
        shutil.move(thumbs, cache / "thumbs")
        (cache / "wave.json").write_text(json.dumps(peaks))
        current["meta"].update(info)
        current["preview"] = dict(
            audio=audio,
            generation=uuid.uuid4().hex,
            interval=interval,
            thumbs=len(list((cache / "thumbs").glob("*.jpg"))),
        )
        save(current)
    return dict(output="", message="Frame index, proxy, waveform and thumbnails ready.")


def thumbnail(key, frame):
    doc = load(key)
    media.unchanged(doc["meta"])
    frame = int(frame)
    seconds = at(doc, frame)
    path = directory(key) / "stills" / f"{frame}.jpg"
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        target = path.with_name(uuid.uuid4().hex + ".jpg")
        try:
            media.run(
                media.ffmpeg(
                    [
                        "-ss",
                        f"{seconds:.9f}",
                        "-i",
                        doc["meta"]["path"],
                        "-map",
                        "0:V:0",
                        "-frames:v",
                        "1",
                        "-vf",
                        "scale=640:-2",
                        target,
                    ]
                )
            )
            target.replace(path)
        finally:
            target.unlink(missing_ok=True)
    os.utime(path, None)
    return path


def detect(d, work, report=lambda p: None):
    import scene_detect

    doc = load(d["id"])
    media.unchanged(doc["meta"])
    # Results are cached by source stamp, engine and detection settings.
    parameters = dict(
        detectorVersion=2,
        engine=d.get("engine", "ffmpeg"),
        threshold=float(d.get("threshold", 10)),
        minimum=float(d.get("minimum", 1)),
    )
    import hashlib

    key = hashlib.sha256(
        json.dumps([doc["meta"]["stamp"], parameters], sort_keys=True).encode()
    ).hexdigest()
    cache = directory(doc["id"]) / (key + ".json")
    if cache.exists():
        found = json.loads(cache.read_text())
    else:
        found = scene_detect.detect(doc, parameters, work, report)
        media.unchanged(doc["meta"])
        cache.write_text(json.dumps(found))
    with lock(doc["id"]):
        current = load(doc["id"])
        state = copy.deepcopy(current["state"])
        protected = [
            c for c in state["cuts"] if c.get("edited") or c["kind"] == "manual"
        ]
        for cut in found:
            if not any(
                abs(at(current, c["frame"]) - at(current, cut["frame"]))
                < parameters["minimum"]
                for c in protected
            ):
                protected.append(
                    dict(cut, id=uuid.uuid4().hex, status="suggested", edited=False)
                )
        state["cuts"] = sorted(protected, key=lambda c: c["frame"])
        commit(current, state)
    return dict(
        output="",
        message=f"{len(found)} boundary suggestions; manual/reviewed boundaries retained. Nothing exported.",
    )


def api(d):
    action = d["action"]
    if action == "models_info":
        import scene_models

        return scene_models.catalog()
    if action == "create":
        return create(d["path"], d.get("name"))
    if action == "projects":
        with db() as c:
            rows = c.execute(
                "SELECT document,updated FROM projects ORDER BY updated DESC LIMIT 100"
            ).fetchall()
        return dict(
            projects=[
                dict(
                    id=(doc := json.loads(r[0]))["id"],
                    name=doc["name"],
                    path=doc["meta"]["path"],
                    updated=r[1],
                )
                for r in rows
            ]
        )
    if action == "load":
        return public(load(d["id"]))
    if action == "edit":
        return edit(d)
    if action == "position":
        doc = load(d["id"])
        n = int(d["frame"]) if "frame" in d else nearest(doc, d["time"])
        return dict(
            frame=n, time=at(doc, n), originalPTS=at(doc, n) + doc["meta"]["firstPTS"]
        )
    if action == "wave":
        return dict(peaks=json.loads((directory(d["id"]) / "wave.json").read_text()))
    if action == "export_review":
        import scene_export

        return scene_export.review(d)
    raise ValueError("Unknown scene action")


def process(d, work, report):
    action = d["action"]
    if action == "prepare":
        return prepare(d, work, report)
    if action == "detect":
        return detect(d, work, report)
    if action == "export":
        import scene_export

        return scene_export.export(d, work, report)
    if action in ("characters", "models"):
        import scene_characters

        return scene_characters.process(d, work, report)
    raise ValueError("Unknown queued scene action")


def serve(req, endpoint):
    from urllib.parse import urlsplit, parse_qs

    parsed = urlsplit(endpoint)
    bits = parsed.path.split("/")
    try:
        key, name = bits[0], bits[1]
        directory(key)
        if name == "proxy.mp4":
            path, mime = directory(key) / name, "video/mp4"
            if path.is_file():
                os.utime(path, None)
        elif name == "thumb":
            path, mime = (
                thumbnail(key, int(parse_qs(parsed.query)["frame"][0])),
                "image/jpeg",
            )
        elif name == "faces" and re.fullmatch(r"[a-f0-9]{32}\.jpg", bits[2]):
            path, mime = directory(key) / "faces" / bits[2], "image/jpeg"
        elif name == "thumbs" and re.fullmatch(r"\d{4}\.jpg", bits[2]):
            path, mime = directory(key) / "thumbs" / bits[2], "image/jpeg"
        else:
            return req.send_error(404)
        return media.serve_file(req, path, mime)
    except (ValueError, KeyError, IndexError, OSError):
        return req.send_error(404)


def cleanup(days=7):
    """Remove only expired generated assets; project state/index/history remain durable."""
    cutoff = time.time() - max(1, int(days)) * 86400
    removed = 0
    with db() as c:
        rows = c.execute("SELECT id,document FROM projects").fetchall()

    def refs(value):
        if isinstance(value, str) and re.fullmatch(r"faces/[a-f0-9]{32}\.jpg", value):
            return {value}
        if isinstance(value, dict):
            return set().union(*(refs(v) for v in value.values()), set())
        if isinstance(value, list):
            return set().union(*(refs(v) for v in value), set())
        return set()

    for key, encoded in rows:
        root = directory(key)
        pinned = refs(json.loads(encoded))
        for folder in ("stills", "faces"):
            asset_dir = root / folder
            if not asset_dir.is_dir():
                continue
            for path in asset_dir.glob("*.jpg"):
                relative = folder + "/" + path.name
                if (
                    not path.is_symlink()
                    and path.stat().st_mtime < cutoff
                    and relative not in pinned
                ):
                    path.unlink()
                    removed += 1
        proxy = root / "proxy.mp4"
        if proxy.is_file() and proxy.stat().st_mtime < cutoff:
            proxy.unlink()
            (root / "wave.json").unlink(missing_ok=True)
            shutil.rmtree(root / "thumbs", ignore_errors=True)
            removed += 1
        for path in root.glob("*.json"):
            if (
                re.fullmatch(r"[a-f0-9]{64}\.json", path.name)
                and path.stat().st_mtime < cutoff
            ):
                path.unlink()
                removed += 1
    models = home() / "models"
    if models.is_dir():
        for path in models.glob("*.part"):
            if not path.is_symlink() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
    return dict(removed=removed)
