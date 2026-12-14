"""Project-local reviewed character labels; analysis adapters are optional."""

import uuid
import video_common as media


def edit(doc, state, d):
    action = d["operation"]
    chars = {c["id"]: c for c in state["characters"]}
    if action == "character_add":
        state["characters"].append(
            dict(id=uuid.uuid4().hex, name=media.safe_name(d["name"]))
        )
    elif action == "character_name":
        chars[d["character"]]["name"] = media.safe_name(d["name"])
    elif action == "character_confirm":
        for observation in state["observations"]:
            if observation.get("character") == d["character"]:
                observation.update(manual=True, uncertain=False)
    elif action == "character_merge":
        target = d["target"]
        sources = set(d["characters"])
        if target not in chars or sources - set(chars):
            raise ValueError("Unknown characters")
        for key in sources:
            chars[target].setdefault("examples", []).extend(
                x
                for x in chars[key].get("examples", [])
                if x not in chars[target].get("examples", [])
            )
        for observation in state["observations"]:
            if (
                observation.get("character") in sources
                or observation.get("character") == target
            ):
                observation.update(character=target, manual=True, uncertain=False)
        state["characters"] = [
            c
            for c in state["characters"]
            if c["id"] not in sources or c["id"] == target
        ]
    elif action == "character_split":
        ids = set(d["observations"])
        found = [o for o in state["observations"] if o["id"] in ids]
        if len(found) != len(ids):
            raise ValueError("Unknown appearances")
        key = uuid.uuid4().hex
        state["characters"].append(
            dict(
                id=key,
                name=media.safe_name(d["name"]),
                examples=[o["id"] for o in found if o.get("thumbnail")],
                **(
                    {"thumbnail": found[0]["thumbnail"]}
                    if found and found[0].get("thumbnail")
                    else {}
                ),
            )
        )
        for character in state["characters"]:
            if character["id"] != key:
                character["examples"] = [
                    v for v in character.get("examples", []) if v not in ids
                ]
        for observation in found:
            observation.update(character=key, manual=True)
    elif action == "character_reassign":
        moved = set(d["observations"])
        for character in state["characters"]:
            if character["id"] != d.get("character"):
                character["examples"] = [
                    v for v in character.get("examples", []) if v not in moved
                ]
        if d.get("character") is not None and d["character"] not in chars:
            raise ValueError("Unknown character")
        for observation in state["observations"]:
            if observation["id"] in d["observations"]:
                observation.update(
                    character=d.get("character"), manual=True, uncertain=False
                )
                if d.get("character") and observation.get("thumbnail"):
                    chars[d["character"]].setdefault("examples", []).append(
                        observation["id"]
                    )
    elif action == "assign":
        start, end = int(d["start"]), int(d["end"])
        keys = list(dict.fromkeys(d["characters"]))
        if not 0 <= start < end <= doc["meta"]["frameCount"] or set(keys) - set(chars):
            raise ValueError("Invalid character assignment")
        state["manualAssignments"] = [
            r for r in state.get("manualAssignments", []) if r != [start, end]
        ] + [[start, end]]
        if d.get("primary") and d["primary"] not in keys:
            raise ValueError(
                "Primary character must be among the selected scene characters"
            )
        # A manual scene label overrides sampled evidence within that region.
        state["observations"] = [
            o for o in state["observations"] if not start <= o["frame"] < end
        ]
        state["observations"].extend(
            dict(
                id=uuid.uuid4().hex,
                frame=start,
                character=k,
                manual=True,
                scope=[start, end],
                primary=k == (d.get("primary") or (keys[0] if keys else None)),
                uncertain=False,
            )
            for k in keys
        )
    else:
        raise ValueError("Unknown character edit")


def feature_db(key):
    import scenepack

    c = scenepack.Connection(str(scenepack.directory(key) / "features.sqlite"))
    c.execute(
        "CREATE TABLE IF NOT EXISTS features(id TEXT PRIMARY KEY,mode TEXT,vector TEXT,crop TEXT)"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS detections(key TEXT PRIMARY KEY,record TEXT,updated REAL)"
    )
    return c


def vector(key, feature, mode):
    import json

    with feature_db(key) as c:
        row = c.execute(
            "SELECT vector FROM features WHERE id=? AND mode=?", (feature, mode)
        ).fetchone()
    return json.loads(row[0]) if row else None


def store_face(key, mode, face, folder):
    import json
    import cv2

    if face.get("stored"):
        return face["stored"]
    identifier = uuid.uuid4().hex
    name = identifier + ".jpg"
    target = folder / name
    if not cv2.imwrite(str(target), face["crop"]):
        raise ValueError("Could not save face thumbnail")
    with feature_db(key) as c:
        c.execute(
            "INSERT INTO features VALUES (?,?,?,?)",
            (identifier, mode, json.dumps(face["feature"]), "faces/" + name),
        )
    return identifier, "faces/" + name


def process(d, work, report):
    import copy
    import json
    import math
    from pathlib import Path
    import scenepack as scene
    import scene_models

    if d["action"] == "models":
        return scene_models.download(d["keys"], d.get("confirm"), report)
    mode = d.get("mode", "live")
    paths = scene_models.require(mode)
    try:
        from scene_inference import Engine

        engine = Engine(
            mode, paths, float(d.get("confidence", 0.7 if mode == "live" else 0.31))
        )
    except ImportError:
        raise ValueError(
            "Install the optional scene runtime using media-tools-setup-scenes; model inference was not run"
        ) from None
    threshold = float(d.get("distance", 0.55 if mode == "live" else 0.184))
    if not 0 < threshold <= 2:
        raise ValueError("Invalid similarity distance")
    doc = scene.load(d["id"])
    media.unchanged(doc["meta"])
    original_revision = doc["revision"]
    folder = scene.directory(doc["id"]) / "faces"
    folder.mkdir(exist_ok=True)
    import cv2

    if d.get("operation") == "reference":
        if d.get("character") not in {c["id"] for c in doc["state"]["characters"]}:
            raise ValueError("Choose a character for the reference")
        from PIL import Image

        p = Path(d["path"]).expanduser().resolve(strict=True)
        if p.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("Reference image limit is 20 MiB")
        with Image.open(p) as im:
            if im.width * im.height > 20_000_000:
                raise ValueError("Reference image is too large")
            im = im.convert("RGB")
            im.thumbnail((1280, 1280))
            image = engine.np.asarray(im)[:, :, ::-1].copy()
        faces = engine.faces(image)
        if len(faces) != 1:
            raise ValueError(
                "Reference must contain exactly one detected face; crop the intended face first"
            )
        identifier, thumb = store_face(doc["id"], mode, faces[0], folder)
        with scene.lock(doc["id"]):
            current = scene.load(doc["id"])
            if current["revision"] != original_revision:
                raise ValueError(
                    "Project changed during reference analysis; inspect and retry"
                )
            state = copy.deepcopy(current["state"])
            character = next(
                c for c in state["characters"] if c["id"] == d["character"]
            )
            character.setdefault("examples", []).append(identifier)
            character["thumbnail"] = thumb
            scene.commit(current, state)
        return dict(
            output="",
            message="Local reference face analysed and saved. No source media changed.",
        )
    interval = float(d.get("interval", 2))
    limit = int(d.get("maxSamples", 5000))
    if not 0.1 <= interval <= 60 or not 1 <= limit <= 100000:
        raise ValueError("Invalid sampling interval/budget")
    duration = doc["meta"]["timelineDuration"]
    if math.ceil(duration / interval) + len(scene.clips(doc)) > limit:
        raise ValueError(
            "Sampling budget is too small; increase interval/budget explicitly. No scenes were discarded."
        )
    # Uniform sampling plus every clip midpoint; indexed frames avoid nominal-FPS errors.
    samples = {
        scene.nearest(doc, i * interval) for i in range(math.ceil(duration / interval))
    }
    samples.update(
        (row["startFrame"] + row["endFrame"] - 1) // 2 for row in scene.clips(doc)
    )
    samples = sorted(samples)
    state = copy.deepcopy(doc["state"])
    state["observations"] = [
        o for o in state["observations"] if o.get("manual") or o.get("mode") != mode
    ]
    representatives = {
        c["id"]: [
            v
            for key in c.get("examples", [])
            if (v := vector(doc["id"], key, mode)) is not None
        ]
        for c in state["characters"]
    }
    previous = []
    observations = []
    processed = 0
    capture = cv2.VideoCapture(doc["meta"]["path"])
    if not capture.isOpened():
        raise ValueError("Optional decoder could not open source")
    try:
        # Decode sequentially and retain one frame, even for full-length movies.
        target_index = 0
        frame_index = 0
        while target_index < len(samples):
            ok, image = capture.read()
            if not ok:
                break
            if frame_index != samples[target_index]:
                frame_index += 1
                continue
            seen = set()
            current = []
            import hashlib, time

            cache_key = hashlib.sha256(
                json.dumps(
                    [
                        doc["meta"]["stamp"],
                        mode,
                        engine.confidence,
                        frame_index,
                        "pipeline-1",
                    ],
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            with feature_db(doc["id"]) as c:
                cached = c.execute(
                    "SELECT record FROM detections WHERE key=?", (cache_key,)
                ).fetchone()
            faces = []
            if cached:
                for item in json.loads(cached[0]):
                    value = vector(doc["id"], item["feature"], mode)
                    if (
                        value is None
                        or not (
                            scene.directory(doc["id"]) / item["thumbnail"]
                        ).is_file()
                    ):
                        cached = None
                        faces = []
                        break
                    faces.append(
                        dict(
                            item,
                            feature=value,
                            stored=[item["feature"], item["thumbnail"]],
                        )
                    )
            if not cached:
                faces = engine.faces(image)
                records = []
                for face in faces:
                    identifier, thumb = store_face(doc["id"], mode, face, folder)
                    face["stored"] = [identifier, thumb]
                    records.append(
                        dict(
                            feature=identifier,
                            thumbnail=thumb,
                            box=face["box"],
                            confidence=face["confidence"],
                        )
                    )
                with feature_db(doc["id"]) as c:
                    c.execute(
                        "INSERT OR REPLACE INTO detections VALUES (?,?,?)",
                        (cache_key, json.dumps(records), time.time()),
                    )

            def overlap(a, b):
                intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
                    0, min(a[3], b[3]) - max(a[1], b[1])
                )
                union = (
                    max(0, (a[2] - a[0]) * (a[3] - a[1]))
                    + max(0, (b[2] - b[0]) * (b[3] - b[1]))
                    - intersection
                )
                return intersection / max(1, union)

            corrected = [
                o
                for o in state["observations"]
                if o.get("manual") and o["frame"] == frame_index and o.get("box")
            ]
            for face in faces:
                if any(overlap(o["box"], face["box"]) >= 0.6 for o in corrected):
                    continue
                scores = []
                for key, vectors in representatives.items():
                    if key in seen or not vectors:
                        continue
                    scores.append(
                        (min(engine.distance(face["feature"], v) for v in vectors), key)
                    )
                scores.sort()
                best = scores[0] if scores else (float("inf"), None)
                ambiguous = (
                    len(scores) > 1 and scores[1][0] - best[0] < threshold * 0.15
                )
                matched = best[1] if best[0] <= threshold else None
                if matched is None:
                    matched = uuid.uuid4().hex
                    state["characters"].append(
                        dict(id=matched, name="Unnamed " + matched[:6], examples=[])
                    )
                    representatives[matched] = []
                identifier, thumb = store_face(doc["id"], mode, face, folder)
                character = next(c for c in state["characters"] if c["id"] == matched)
                if len(
                    character.get("examples", [])
                ) < 8 and identifier not in character.get("examples", []):
                    character.setdefault("examples", []).append(identifier)
                    representatives[matched].append(face["feature"])
                character.setdefault("thumbnail", thumb)
                # Appearance tracks are conservative: same cluster in adjacent sampled frames.
                prior = next((o for o in previous if o["character"] == matched), None)
                track = (
                    prior["track"]
                    if prior
                    and scene.at(doc, frame_index) - scene.at(doc, prior["frame"])
                    <= interval * 1.5 + 0.2
                    else uuid.uuid4().hex
                )
                observation = dict(
                    id=identifier,
                    frame=frame_index,
                    character=matched,
                    mode=mode,
                    thumbnail=thumb,
                    box=face["box"],
                    confidence=face["confidence"],
                    distance=None if not math.isfinite(best[0]) else best[0],
                    uncertain=ambiguous or best[0] > threshold * 0.85,
                    manual=False,
                    track=track,
                )
                observations.append(observation)
                current.append(observation)
                seen.add(matched)
            previous = current
            target_index += 1
            frame_index += 1
            processed += 1
            if processed % 5 == 0:
                report(processed / len(samples) * 95)
        if target_index != len(samples):
            raise ValueError(
                "Optional decoder missed indexed source frames; no project assignments committed"
            )
    finally:
        capture.release()
    media.unchanged(doc["meta"])
    with scene.lock(doc["id"]):
        current = scene.load(doc["id"])
        if current["revision"] != original_revision:
            raise ValueError(
                "Project changed during analysis. Cached face assets retained; inspect/retry without losing manual edits."
            )
        # Manual region assignments take precedence over sampled model evidence.
        protected = list(state.get("manualAssignments", [])) + [
            o["scope"]
            for o in state["observations"]
            if o.get("manual") and o.get("scope")
        ]
        manual_ids = {o["id"] for o in state["observations"] if o.get("manual")}
        state["observations"].extend(
            o
            for o in observations
            if o["id"] not in manual_ids
            and not any(a <= o["frame"] < b for a, b in protected)
        )
        state["analysis"] = dict(
            mode=mode,
            interval=interval,
            samples=processed,
            appearances=len(observations),
            distance=threshold,
            models=list(paths),
        )
        scene.commit(current, state)
    return dict(
        output="",
        message=f"Local {mode} analysis completed: {processed} sampled frames, {len(observations)} appearances. Review unnamed/uncertain clusters; no-face scenes remain unidentified.",
    )
