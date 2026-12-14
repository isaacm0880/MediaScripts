"""Explainable, one-to-one release alignment. Suggestions never write media."""

from difflib import SequenceMatcher
import json
import math
import re
import unicodedata
import uuid

import music

MIN_SCORE = 55.0


def normalized(value):
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    return " ".join(
        re.findall(
            r"[^\W_]+", "".join(c for c in value if not unicodedata.combining(c))
        )
    )


def text_similarity(left, right):
    a, b = normalized(left), normalized(right)
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else None


def artists(credits):
    return [
        c.get("name") or c["artist"].get("name", "")
        for c in credits or []
        if c.get("artist")
    ]


def number(values):
    try:
        return int(str(values[0]).split("/")[0])
    except (ValueError, TypeError, IndexError):
        return None


def release_tracks(release):
    tracks = []
    media = release.get("media") or []
    for disc_index, medium in enumerate(media, 1):
        disc = medium.get("position") or disc_index
        for index, track in enumerate(medium.get("tracks") or [], 1):
            recording = track.get("recording") or {}
            credits = (
                track.get("artist-credit")
                or recording.get("artist-credit")
                or release.get("artist-credit", [])
            )
            tags = dict(
                title=[track.get("title") or recording.get("title", "")],
                artist=artists(credits),
                albumartist=artists(release.get("artist-credit")),
                album=[release.get("title", "")],
                date=[release.get("date", "")],
                tracknumber=[
                    f"{track.get('position') or index}/{medium.get('track-count') or len(medium.get('tracks', []))}"
                ],
                discnumber=[f"{disc}/{len(media)}"],
                musicbrainz_trackid=[recording.get("id", "")],
                musicbrainz_albumid=[release.get("id", "")],
                musicbrainz_artistid=[
                    c["artist"]["id"] for c in credits if c.get("artist", {}).get("id")
                ],
                musicbrainz_albumartistid=[
                    c["artist"]["id"]
                    for c in release.get("artist-credit", [])
                    if c.get("artist", {}).get("id")
                ],
            )
            original = release.get("release-group", {}).get("first-release-date")
            if original:
                tags["originaldate"] = [original]
            labels = release.get("label-info") or []
            tags["organization"] = [
                l["label"]["name"] for l in labels if l.get("label", {}).get("name")
            ]
            tags["catalognumber"] = [
                l["catalog-number"] for l in labels if l.get("catalog-number")
            ]
            tracks.append(
                dict(
                    index=len(tracks),
                    title=tags["title"][0],
                    artist=tags["artist"],
                    disc=disc,
                    number=track.get("position") or index,
                    duration=(track.get("length") or recording.get("length") or 0)
                    / 1000,
                    recording=recording.get("id"),
                    tags={k: v for k, v in tags.items() if v and any(v)},
                )
            )
    if not media:
        tags = dict(
            title=[release.get("title", "")],
            artist=artists(release.get("artist-credit")),
            musicbrainz_trackid=[release.get("id", "")],
        )
        tracks.append(
            dict(
                index=0,
                title=release.get("title", ""),
                artist=tags["artist"],
                disc=None,
                number=None,
                duration=(release.get("length") or 0) / 1000,
                recording=release.get("id"),
                tags={k: v for k, v in tags.items() if v and any(v)},
            )
        )
    return tracks


def evidence(local, remote, fingerprints=None):
    tags = local["tags"]
    evidence = []

    def add(name, score, weight, detail):
        if score is not None:
            evidence.append((name, score, weight, detail))

    add(
        "title",
        text_similarity(" ".join(tags.get("title", [])), remote["title"]),
        42,
        "title text similarity",
    )
    # Use track artists on compilations; Various Artists is not evidence against a guest.
    if remote["artist"] and not all(
        normalized(a) in ("various artists", "various") for a in remote["artist"]
    ):
        add(
            "artist",
            text_similarity(
                " ".join(tags.get("artist", [])), " ".join(remote["artist"])
            ),
            20,
            "track artist similarity",
        )
    duration = local.get("duration") or 0
    if duration > 0 and remote["duration"] > 0:
        delta = abs(duration - remote["duration"])
        add(
            "duration",
            max(0, 1 - max(0, delta - 2) / 28),
            22,
            f"duration difference {delta:.2f}s",
        )
    for key, label, target, weight in [
        ("tracknumber", "track number", remote["number"], 10),
        ("discnumber", "disc number", remote["disc"], 6),
    ]:
        source = number(tags.get(key, []))
        if source is not None and target is not None:
            add(label, float(source == target), weight, f"{label} {source} vs {target}")
    ids = tags.get("musicbrainz_trackid", [])
    if ids and remote.get("recording"):
        add(
            "recording ID",
            float(remote["recording"] in ids),
            30,
            "existing MusicBrainz recording ID",
        )
    fp = fingerprints or {}
    if remote.get("recording") in fp:
        add(
            "fingerprint",
            max(0, min(1, float(fp[remote["recording"]]))),
            160,
            "AcoustID recording similarity",
        )
    elif fp:
        add("fingerprint", 0, 160, "AcoustID candidates do not include this recording")
    weight = sum(e[2] for e in evidence)
    score = (
        (100 * sum(e[1] * e[2] for e in evidence) / weight * min(1, weight / 65))
        if weight
        else 0
    )
    reasons = [
        f"{name}: {round(value * 100)}% ({detail}; weight {w})"
        for name, value, w, detail in evidence
    ]
    if weight < 65:
        reasons.append(
            f"Limited evidence: {weight}/65 weight available; confidence capped"
        )
    return round(score, 1), reasons


def assignment(scores, columns):
    """Maximum-weight rectangular assignment with dummy unmatched slots.

    Hungarian potentials: O(min(n,m)^2 * max(n,m)), without SciPy or greedily
    consuming a stronger candidate needed by another track.
    """
    n = len(scores)
    if not n or not columns:
        return [None] * n
    transpose = columns < n
    matrix = (
        [[scores[i][j] for i in range(n)] for j in range(columns)]
        if transpose
        else scores
    )
    height, width = len(matrix), len(matrix[0])
    width += height
    u, v, owner, way = (
        [0.0] * (height + 1),
        [0.0] * (width + 1),
        [0] * (width + 1),
        [0] * (width + 1),
    )
    for row in range(1, height + 1):
        owner[0], col = row, 0
        best, used = [math.inf] * (width + 1), [False] * (width + 1)
        while True:
            used[col] = True
            current, delta, next_col = owner[col], math.inf, 0
            for j in range(1, width + 1):
                if not used[j]:
                    value = (
                        matrix[current - 1][j - 1] if j <= len(matrix[0]) else MIN_SCORE
                    )
                    cost = -value - u[current] - v[j]
                    if cost < best[j]:
                        best[j], way[j] = cost, col
                    if best[j] < delta:
                        delta, next_col = best[j], j
            for j in range(width + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    best[j] -= delta
            col = next_col
            if owner[col] == 0:
                break
        while col:
            previous = way[col]
            owner[col] = owner[previous]
            col = previous
    result = [None] * n
    for col in range(1, len(matrix[0]) + 1):
        if owner[col]:
            i, j = (col - 1, owner[col] - 1) if transpose else (owner[col] - 1, col - 1)
            if scores[i][j] >= MIN_SCORE:
                result[i] = j
    return result


def report(session):
    local, remote, scores = session["local"], session["remote"], session["scores"]
    rows, used = [], set()
    for i, track in enumerate(local):
        target = session["assignments"][i]
        alternatives = sorted(range(len(remote)), key=lambda j: (-scores[i][j], j))[:3]
        reasons, confidence, status, proposed = (
            ["No candidate exceeds the match threshold."],
            0,
            "unmatched",
            {},
        )
        if target is not None:
            used.add(target)
            confidence, reasons = evidence(
                track, remote[target], session["fingerprints"].get(track["path"])
            )
            proposed = remote[target]["tags"]
            rival_scores = [scores[i][j] for j in range(len(remote)) if j != target]
            competitors = [scores[k][target] for k in range(len(local)) if k != i]
            ambiguous = any(
                s >= MIN_SCORE and s >= confidence - 8
                for s in rival_scores + competitors
            )
            status = (
                "ambiguous"
                if ambiguous
                else ("confident" if confidence >= 85 else "suggested")
            )
            if ambiguous:
                reasons.append(
                    "Ambiguous: another track or candidate has similar or stronger evidence"
                )
        if track["path"] in session.get("manual", []):
            reasons.append("Assignment selected manually; acceptance was cleared")
        if (
            track["path"] in session["fingerprints"]
            and not session["fingerprints"][track["path"]]
        ):
            reasons.append(
                "AcoustID returned no candidates; using local metadata evidence"
            )
        if track["path"] in session.get("fingerprint_errors", {}):
            reasons.append(
                "Fingerprint unavailable: "
                + session["fingerprint_errors"][track["path"]]
            )
        rows.append(
            dict(
                path=track["path"],
                tags=track["tags"],
                target=target,
                confidence=confidence,
                status=status,
                manual=track["path"] in session.get("manual", []),
                reasons=reasons,
                proposed=proposed,
                alternatives=[
                    dict(target=j, confidence=scores[i][j]) for j in alternatives
                ],
            )
        )
    missing = [r for i, r in enumerate(remote) if i not in used]
    return dict(
        id=session["id"],
        rows=rows,
        tracks=remote,
        missing=missing,
        confidence=round(
            sum(r["confidence"] for r in rows) / max(len(local), len(remote), 1), 1
        ),
        matched=len(used),
        ambiguous=sum(r["status"] == "ambiguous" for r in rows),
        fingerprint_errors=session.get("fingerprint_errors", {}),
    )


def save(session):
    with music.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO matches VALUES (?,?)",
            (session["id"], json.dumps(session)),
        )
    return report(session)


def load(key):
    with music.db() as c:
        row = c.execute("SELECT record FROM matches WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Alignment expired. Compare the release again.")
    return json.loads(row[0])


def align(d):
    local = music.indexed_rows(d["paths"])
    if not local:
        raise ValueError("Select tracks to align")
    remote = release_tracks(d["release"])
    fingerprints, errors = {}, {}
    if d.get("fingerprint"):
        import music_providers

        for track in local:
            try:
                response = music_providers.api(
                    dict(action="fingerprint", path=track["path"])
                )
                if response.get("status") != "ok":
                    raise ValueError("AcoustID lookup failed")
                candidates = {}
                for match in response.get("results", []):
                    for recording in match.get("recordings", []):
                        candidates[recording["id"]] = max(
                            candidates.get(recording["id"], 0),
                            float(match.get("score", 0)),
                        )
                fingerprints[track["path"]] = candidates
            except (ValueError, OSError) as exc:
                errors[track["path"]] = str(exc)
    scores = [
        [evidence(t, r, fingerprints.get(t["path"]))[0] for r in remote] for t in local
    ]
    session = dict(
        id=uuid.uuid4().hex,
        local=local,
        remote=remote,
        scores=scores,
        fingerprints=fingerprints,
        fingerprint_errors=errors,
        manual=[],
        assignments=assignment(scores, len(remote)),
    )
    return save(session)


def reassign(d):
    session = load(d["id"])
    index = next(
        (i for i, t in enumerate(session["local"]) if t["path"] == d["path"]), None
    )
    if index is None:
        raise ValueError("Track is not in this alignment")
    target = d.get("target")
    if target is not None and (
        type(target) is not int or not 0 <= target < len(session["remote"])
    ):
        raise ValueError("Invalid release track")
    assignments = session["assignments"]
    previous = assignments[index]
    if (
        target is not None
        and target in assignments
        and assignments.index(target) != index
    ):
        other = assignments.index(target)
        assignments[other] = previous
        session["manual"].append(session["local"][other]["path"])
    assignments[index] = target
    session["manual"].append(d["path"])
    return save(session)


def plan(d):
    session = load(d["id"])
    accepted = d.get("accepted") or {}
    if not accepted or not any(accepted.values()):
        raise ValueError("Accept at least one field first")
    snapshots = {r["path"]: r for r in session["local"]}
    for row in music.indexed_rows(list(accepted)):
        if (
            row["path"] not in snapshots
            or row["stamp"] != snapshots[row["path"]]["stamp"]
        ):
            raise ValueError("Library changed since alignment. Compare again.")
    return music.plan(dict(paths=list(accepted), perFile=accepted, changes={}))
