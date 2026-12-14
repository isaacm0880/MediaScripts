"""Non-destructive audio timelines and disk-backed FLAC previews."""

import array
import json
import math
from pathlib import Path
import re
import secrets
import subprocess as sp
import tempfile

import audio

cache = tempfile.TemporaryDirectory(prefix="media-studio-")
root = Path(cache.name)


def num(value, low, high):
    x = float(value)
    if not low <= x <= high:
        raise ValueError(f"Expected {low} to {high}")
    return x


def effects(items):
    filters = []
    for item in items:
        if item.get("off"):
            continue

        def n(key, a, b):
            return num(item[key], a, b)

        kind = item["kind"]
        if kind == "Muffler":
            filters.append(
                f"lowpass=f={n('cutoff', 40, 18000)}:t=q:w={n('resonance', 0.1, 10)}:mix={n('strength', 0, 100) / 100}"
            )
            filters.append(f"volume={n('gain', -36, 12)}dB")
            wet = n("reverb", 0, 90) / 100
            if wet:
                filters.append(f"aecho=1:0.85:35|61|93:{wet}|{wet * 0.6}|{wet * 0.3}")
        elif kind == "Echo":
            filters.append(
                f"aecho=1:0.8:{n('delay', 10, 1500)}:{n('decay', 1, 90) / 100}"
            )
        elif kind == "Equaliser":
            for key, f in [("bass", 100), ("mid", 1000), ("treble", 6000)]:
                filters.append(
                    f"equalizer=f={f}:width_type=q:w=0.8:g={n(key, -18, 18)}"
                )
        elif kind == "Speed & pitch":
            speed = n("speed", 0.5, 2)
            pitch = 2 ** (n("pitch", -12, 12) / 12)
            filters.append(f"rubberband=tempo={speed}:pitch={pitch}")
        elif kind == "Normalise":
            filters.append(f"loudnorm=I={n('LUFS', -32, -8)}:TP=-1.5:LRA=11")
        elif kind == "Denoise":
            filters.append(f"afftdn=nr={n('reduction', 1, 40)}")
        elif kind == "High pass":
            filters.append(f"highpass=f={n('cutoff', 20, 5000)}")
        else:
            raise ValueError("Unknown effect")
    return filters


def source(path, track):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Choose a file")
    meta = audio.inspect(path)
    track = int(track)
    if not 0 <= track < len(meta["streams"]):
        raise ValueError("Missing audio track")
    stream = meta["streams"][track]
    return dict(
        path=str(path),
        track=track,
        start=0,
        end=float(stream.get("duration") or meta["format"]["duration"]),
        rate=int(stream["sample_rate"]),
        channels=stream["channels"],
    )


def render(data, work, report=None, preview=False):
    first = source(data["path"], data["track"])
    clips = data.get("clips") or [first]
    rate = first["rate"]
    layout = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}.get(first["channels"])
    if not layout:
        raise ValueError("Use mono, stereo, 5.1 or 7.1 audio.")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", first["path"]]
    graph = []
    duration = 0
    for i, c in enumerate(clips):
        src = source(c["path"], c["track"])
        a = num(c["start"], 0, src["end"])
        b = num(c["end"], a + 0.00001, src["end"] + 0.001)
        duration += b - a
        cmd += ["-ss", str(a), "-t", str(b - a), "-i", src["path"]]
        graph.append(
            f"[{i + 1}:a:{src['track']}]asetpts=PTS-STARTPTS,aresample={rate},aformat=channel_layouts={layout}[c{i}]"
        )
    graph.append(
        "".join(f"[c{i}]" for i in range(len(clips)))
        + f"concat=n={len(clips)}:v=0:a=1[base]"
    )

    def sections(label, parts, out):
        if not parts:
            raise ValueError("Keep some audio.")
        graph.append(
            f"[{label}]asplit={len(parts)}"
            + "".join(f"[s{out}{i}]" for i in range(len(parts)))
        )
        for i, (a, b, fx) in enumerate(parts):
            chain = [
                f"atrim=start={a}:end={b}",
                "asetpts=PTS-STARTPTS",
                *fx,
                f"aresample={rate}",
            ]
            graph.append(f"[s{out}{i}]" + ",".join(chain) + f"[p{out}{i}]")
        graph.append(
            "".join(f"[p{out}{i}]" for i in range(len(parts)))
            + f"concat=n={len(parts)}:v=0:a=1[{out}]"
        )

    cuts = data.get("cuts", [])
    region = data.get("region") or [0, duration]
    left = num(region[0], 0, duration)
    right = num(region[1], left + 0.00001, duration + 0.001)
    # Partition on source time before any tempo changes.
    spans = []
    prev = 0
    for a, b in sorted(cuts):
        a = num(a, prev, duration)
        b = num(b, a, duration + 0.001)
        if prev < a:
            spans.append((prev, a))
        prev = b
    if prev < duration:
        spans.append((prev, duration))
    fx = effects(data.get("effects", []))
    parts = []
    for a, b in spans:
        for x, y, chain in [
            (a, min(left, b), []),
            (max(a, left), min(b, right), fx),
            (max(right, a), b, []),
        ]:
            if y > x:
                parts.append((x, y, chain))
    sections("base", parts, "edited")
    fades = []
    for key, kind in [("fadeIn", "in"), ("fadeOut", "out")]:
        t = num(data.get(key, 0), 0, 600)
        if t:
            if kind == "out":
                fades.append("areverse")
            fades.append(f"afade=t=in:d={t}")
            if kind == "out":
                fades.append("areverse")
    graph.append("[edited]" + ",".join(fades or ["anull"]) + "[out]")
    fmt = "flac" if preview else data["format"]
    ext, codec = ("mkv", "flac") if fmt == "video" else audio.FORMATS[fmt]
    cmd += [
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[out]",
        "-c:a",
        codec,
        "-map_metadata",
        "0",
    ]
    if fmt == "video":
        cmd += ["-map", "0:V", "-c:v", "copy", "-map", "0:s?", "-c:s", "copy"]
        subtitles = json.loads(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "s",
                    "-show_streams",
                    "-of",
                    "json",
                    first["path"],
                ]
            )
        )["streams"]
        for index, stream in enumerate(subtitles):
            if stream.get("codec_name") == "mov_text":
                cmd += [f"-c:s:{index}", "srt"]
    if not preview and fmt in ("mp3", "flac", "aac"):
        streams = json.loads(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_streams",
                    "-of",
                    "json",
                    first["path"],
                ]
            )
        )["streams"]
        for stream in streams:
            if stream.get("disposition", {}).get("attached_pic"):
                cmd += [
                    "-map",
                    f"0:{stream['index']}",
                    "-c:v",
                    "copy",
                    "-disposition:v",
                    "attached_pic",
                ]
                break
    if fmt in ("mp3", "opus", "aac"):
        cmd += ["-b:a", "192k"]
    name = secrets.token_hex(16) if preview else Path(first["path"]).stem + "-studio"
    target = work / (name + "." + ext)
    try:
        return audio.encode(cmd, target, duration, report)
    except Exception:
        if preview:
            target.unlink(missing_ok=True)
        raise


def peaks(path):
    duration = float(audio.inspect(path)["format"]["duration"])
    size = max(1, math.ceil(duration * 8000 / 24000))
    values = []
    with sp.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "-",
        ],
        stdout=sp.PIPE,
    ) as proc:
        while raw := proc.stdout.read(size * 2):
            samples = array.array("h", raw)
            values.append(max(max(samples), -min(samples)))
    return dict(duration=duration, peaks=values)


def media(token):
    if not re.fullmatch(r"[a-f0-9]{32}\.flac", token):
        raise ValueError("Invalid preview")
    return root / token


def serve(req, token):
    try:
        f = media(token).open("rb")
    except (OSError, ValueError):
        return req.send_error(404)
    with f:
        length = f.seek(0, 2)
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", req.headers.get("Range", ""))
        start, end = (
            (int(match[1]), min(length - 1, int(match[2] or length - 1)))
            if match
            else (0, length - 1)
        )
        if start > end:
            return req.send_error(416)
        req.send_response(206 if match else 200)
        req.send_header("Accept-Ranges", "bytes")
        req.send_header("Content-Type", "audio/flac")
        req.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if match:
            req.send_header("Content-Range", f"bytes {start}-{end}/{length}")
        req.send_header("Content-Length", str(end - start + 1))
        req.end_headers()
        f.seek(start)
        try:
            while start <= end:
                chunk = f.read(min(65536, end - start + 1))
                if not chunk:
                    break
                req.wfile.write(chunk)
                start += len(chunk)
        except (ConnectionError, BrokenPipeError):
            pass


def api(d):
    action = d["action"]
    if action == "source":
        return dict(
            clip=source(d["path"], d["track"]),
            **audio.tracks(Path(d["path"]).expanduser().resolve()),
        )
    if action == "preview":
        path = Path(render(d, root, preview=True)["output"])
        try:
            return dict(token=path.name, **peaks(path))
        except Exception:
            path.unlink(missing_ok=True)
            raise
    path = media(d["token"])
    if action == "release":
        path.unlink(missing_ok=True)
        return {}
    if action == "detect":
        threshold = num(d["threshold"], -90, -10)
        minimum = num(d["minimum"], 0.05, 60)
        pad = num(d["padding"], 0, 5)
        log = sp.run(
            [
                "ffmpeg",
                "-nostdin",
                "-i",
                path,
                "-af",
                f"silencedetect=n={threshold}dB:d={minimum}",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stderr
        pairs = re.findall(
            r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", log, re.S
        )
        return dict(
            ranges=[
                [float(a) + pad, float(b) - pad]
                for a, b in pairs
                if float(b) - float(a) > 2 * pad
            ]
        )
    raise ValueError("Invalid studio action")
