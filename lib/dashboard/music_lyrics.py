"""Unicode plain/LRC parsing, validation and embedded/sidecar discovery."""

import re
from pathlib import Path

STAMP = re.compile(r"\[(\d+):([0-5]\d(?:\.\d{1,3})?)\]")
WORD = re.compile(r"<(\d+):([0-5]\d(?:\.\d{1,3})?)>")
META = re.compile(r"^\[([A-Za-z]+):([^\]]*)\]$")


def timestamp(value):
    if value is None:
        return ""
    if value < 0:
        raise ValueError("Negative lyric timestamp")
    value = round(float(value) * 1000)
    return f"{value // 60000:02}:{(value // 1000) % 60:02}.{value % 1000:03}"


def parse(text):
    text = str(text).lstrip("\ufeff")
    rows, errors, metadata = [], [], []
    offset = 0
    previous = -1
    for source, line in enumerate(text.splitlines(), 1):
        meta = META.fullmatch(line)
        if meta:
            metadata.append(line)
            if meta[1].lower() == "offset":
                try:
                    offset = int(meta[2]) / 1000
                except ValueError:
                    errors.append(f"Line {source}: invalid offset")
            continue
        matches = list(STAMP.finditer(line))
        leading = []
        end = 0
        for m in matches:
            if m.start() != end:
                break
            leading.append(m)
            end = m.end()
        if not leading and (
            re.match(r"^\[[-\d]", line) or re.match(r"^\[[A-Za-z]+:", line)
        ):
            errors.append(f"Line {source}: invalid timestamp or metadata")
        if re.search(r"<\d[^>]*>", line) and len(WORD.findall(line)) != len(
            re.findall(r"<\d[^>]*>", line)
        ):
            errors.append(f"Line {source}: invalid word timestamp")
        body = line[end:]
        words = []
        tokens = list(WORD.finditer(body))
        for i, m in enumerate(tokens):
            time = int(m[1]) * 60 + float(m[2])
            word = body[
                m.end() : tokens[i + 1].start() if i + 1 < len(tokens) else len(body)
            ]
            if words and time < words[-1]["time"]:
                errors.append(f"Line {source}: word timestamps out of order")
            words.append(dict(time=time, text=word))
        plain = WORD.sub("", body)
        times = [int(m[1]) * 60 + float(m[2]) for m in leading] or [None]
        if leading:
            if times[0] < previous:
                errors.append(f"Line {source}: timestamps out of order")
            previous = times[0]
            if times != sorted(times):
                errors.append(f"Line {source}: repeated timestamps out of order")
            if words and words[0]["time"] < times[0]:
                errors.append(f"Line {source}: word begins before the line")
        for time in times:
            rows.append(
                dict(
                    time=time,
                    text=plain,
                    content=body,
                    prefix=body[: tokens[0].start()] if tokens else "",
                    words=words,
                    source=source,
                )
            )
    for row in rows:
        if row["time"] is not None:
            row["time"] += offset
            if row["time"] < 0:
                errors.append(f"Line {row['source']}: negative timestamp after offset")
        row["words"] = [dict(w, time=w["time"] + offset) for w in row["words"]]
        if any(w["time"] < 0 for w in row["words"]):
            errors.append(f"Line {row['source']}: negative word timestamp")
    return dict(
        lines=rows,
        metadata=metadata,
        offset=offset,
        errors=list(dict.fromkeys(errors)),
        timed=any(r["time"] is not None for r in rows),
        enhanced=any(r["words"] for r in rows),
    )


def validate(text):
    result = parse(text)
    if result["errors"]:
        raise ValueError("; ".join(result["errors"]))
    return result


def read(path):
    import music

    tags = music.read(path)[0]
    embedded = "\n".join(tags.get("lyrics", []))
    synced = "\n".join(tags.get("syncedlyrics", []))
    if not synced and parse(embedded)["timed"]:
        synced = embedded
    native = []
    import mutagen

    raw = mutagen.File(path)
    for frame in getattr(raw.tags, "getall", lambda _: [])("SYLT"):
        native.append(
            dict(language=frame.lang, description=frame.desc, format=frame.format)
        )
        if not synced and frame.format == 2:
            synced = "\n".join(
                "[" + timestamp(ms / 1000) + "]" + text for text, ms in frame.text
            )
    sidecar = Path(path).with_suffix(".lrc")
    external = None
    if sidecar.is_file() and not sidecar.is_symlink():
        if sidecar.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("LRC sidecar exceeds 2 MiB")
        external = sidecar.read_text(encoding="utf-8-sig")
    return dict(
        plain=embedded
        if not parse(embedded)["timed"]
        else "\n".join(r["text"] for r in parse(embedded)["lines"]),
        synced=synced,
        sidecar=external,
        sidecarPath=str(sidecar),
        native=native,
        parsed=parse(synced or external or embedded),
        instrumental=tags.get("instrumental", []) == ["1"],
    )
