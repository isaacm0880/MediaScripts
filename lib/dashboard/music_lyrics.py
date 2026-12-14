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
        if re.search(r"<[-\d][^>]*>", line) and len(WORD.findall(line)) != len(
            re.findall(r"<[-\d][^>]*>", line)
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
    for i, row in enumerate(rows[:-1]):
        next_time = rows[i + 1]["time"]
        if (
            row["words"]
            and next_time is not None
            and row["words"][-1]["time"] > next_time
        ):
            errors.append(
                f"Line {row['source']}: word timestamp extends past the next line"
            )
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


def sylt_lrc(frame):
    """Retain word timing when native entries explicitly delimit lyric lines."""
    if frame.format != 2:
        return ""
    if not any("\n" in text for text, _ in frame.text):
        return "\n".join(
            "[" + timestamp(ms / 1000) + "]" + text for text, ms in frame.text
        )
    lines, entries = [], []
    for text, ms in frame.text:
        entries.append((text.rstrip("\r\n"), ms))
        if text.endswith("\n"):
            lines.append(entries)
            entries = []
    if entries:
        lines.append(entries)
    return "\n".join(
        "["
        + timestamp(line[0][1] / 1000)
        + "]"
        + (
            "".join("<" + timestamp(ms / 1000) + ">" + text for text, ms in line)
            if len(line) > 1
            else line[0][0]
        )
        for line in lines
    )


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
            synced = sylt_lrc(frame)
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
        variants=native_variants(raw),
        parsed=parse(synced or external or embedded),
        instrumental=tags.get("instrumental", []) == ["1"],
    )


def native_variants(raw):
    result = {"plain": [], "synced": []}
    for kind, frame_id in [("plain", "USLT"), ("synced", "SYLT")]:
        for frame in getattr(raw.tags, "getall", lambda _: [])(frame_id):
            text = (
                frame.text
                if kind == "plain"
                else sylt_lrc(frame)
                if frame.format == 2
                else ""
            )
            result[kind].append(
                dict(
                    id=frame.HashKey,
                    language=frame.lang,
                    description=frame.desc,
                    text=text,
                    readOnly=kind == "synced" and frame.format != 2,
                )
            )
    return result


def validate_native(path, request):
    import mutagen
    from mutagen.id3 import ID3, USLT, SYLT

    raw = mutagen.File(path)
    if raw.tags is None:
        raw.add_tags()
    if not isinstance(raw.tags, ID3):
        raise ValueError("Native language frames require MP3/WAV/AIFF ID3 tags")
    output = {}
    for kind, spec in request.items():
        if kind not in ("plain", "synced"):
            raise ValueError("Invalid native lyrics field")
        spec = dict(spec)
        language = spec.get("language", "eng")
        description = spec.get("description", "MediaScripts")
        if not re.fullmatch("[a-zA-Z]{3}", language) or len(description) > 250:
            raise ValueError(
                "Native lyrics need a three-letter language code and short description"
            )
        target = spec.get("id")
        if target:
            if target not in raw.tags or raw.tags[target].FrameID != (
                "USLT" if kind == "plain" else "SYLT"
            ):
                raise ValueError("Selected native lyric frame changed")
            if kind == "synced" and raw.tags[target].format != 2:
                raise ValueError(
                    "Frame-based SYLT is read-only; export/re-time a new millisecond frame"
                )
        text = spec.get("text", "")
        if kind == "synced" and text:
            parsed = validate(text)
            if not parsed["timed"]:
                raise ValueError("Native synced lyrics need explicit timestamps")
        key = (
            ("USLT" if kind == "plain" else "SYLT") + ":" + description + ":" + language
        )
        if key in raw.tags and key != target:
            raise ValueError(
                "A different native language/description frame already exists; select it explicitly"
            )
        output[kind] = dict(spec, language=language, description=description)
    return output


def write_native(path, request):
    import mutagen
    from mutagen.id3 import USLT, SYLT

    request = validate_native(path, request)
    raw = mutagen.File(path)
    if raw.tags is None:
        raw.add_tags()
    for kind, spec in request.items():
        if spec.get("id") and spec["id"] in raw.tags:
            del raw.tags[spec["id"]]
        if not spec.get("text"):
            continue
        if kind == "plain":
            frame = USLT(
                encoding=3,
                lang=spec["language"],
                desc=spec["description"],
                text=spec["text"],
            )
        else:
            parsed = validate(spec["text"])
            entries = []
            for line in parsed["lines"]:
                if line["time"] is None:
                    continue
                if line["words"] and spec.get("mode", "word") == "word":
                    if line.get("prefix"):
                        entries.append((line["prefix"], round(line["time"] * 1000)))
                    entries.extend(
                        (
                            word["text"]
                            + ("\n" if index == len(line["words"]) - 1 else ""),
                            round(word["time"] * 1000),
                        )
                        for index, word in enumerate(line["words"])
                    )
                else:
                    entries.append((line["text"] + "\n", round(line["time"] * 1000)))
            frame = SYLT(
                encoding=3,
                lang=spec["language"],
                desc=spec["description"],
                format=2,
                type=1,
                text=entries,
            )
        raw.tags.add(frame)
    raw.save()
