"""Reviewed video utility plans, shared FFmpeg execution and new-file-only exports."""

import array
from collections import deque
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess as sp
import sys
import time
import uuid

import video_common as media

# Data-only form schema keeps user controls aligned with validated operation options.
COMMON = [
    ("name", "Output name", "text", ""),
    ("hardware", "Try AMD/VA-API, fall back to CPU", "checkbox", False),
]
RANGE = [
    ("start", "Start seconds", "number", 0),
    ("end", "End seconds (0: source end)", "number", 0),
]
FIELDS = {
    "compress": dict(
        label="Target-size compressor",
        fields=[
            ("size", "Target MiB", "number", 10),
            ("audioK", "Audio kbps per track", "number", 128),
        ],
    ),
    "join": dict(
        label="Join compatible videos",
        fields=[("paths", "Additional video paths (one per line)", "textarea", "")],
    ),
    "remux": dict(
        label="Remux without re-encoding",
        fields=[("container", "Container", "select:mkv,mp4,mov,webm", "mkv")],
    ),
    "tracks": dict(
        label="Audio/subtitle track management",
        fields=[
            ("audio", "Audio indices in output order (all/none/0,1)", "text", "all"),
            (
                "subtitles",
                "Subtitle indices in output order (all/none/0,1)",
                "text",
                "all",
            ),
            ("language", "Audio language (optional three-letter code)", "text", ""),
            ("defaultAudio", "Default output audio track (-1: retain)", "number", -1),
        ],
    ),
    "replace_audio": dict(
        label="Replace/add audio tracks",
        fields=[
            ("extra", "New audio file path", "text", ""),
            ("keepAudio", "Retain original audio too", "checkbox", False),
        ],
    ),
    "extract_subtitle": dict(
        label="Extract subtitle track",
        fields=[
            ("subtitle", "Subtitle index", "number", 0),
            ("format", "Subtitle output", "select:srt,ass,copy", "srt"),
        ],
    ),
    "embed_subtitle": dict(
        label="Embed subtitles",
        fields=[
            ("extra", "Subtitle file path", "text", ""),
            ("language", "Subtitle language", "text", "eng"),
        ],
    ),
    "frames": dict(
        label="Extract frames",
        fields=RANGE
        + [
            ("interval", "Seconds between frames", "number", 1),
            ("count", "Maximum frames", "number", 100),
        ],
    ),
    "gif": dict(
        label="Animated GIF",
        fields=RANGE
        + [
            ("width", "Maximum width", "number", 640),
            ("fps", "Animation FPS", "number", 12),
        ],
    ),
    "webp": dict(
        label="Animated WebP",
        fields=RANGE
        + [
            ("width", "Maximum width", "number", 640),
            ("fps", "Animation FPS", "number", 12),
        ],
    ),
    "contact": dict(
        label="Contact sheet",
        fields=RANGE
        + [
            ("columns", "Columns", "number", 4),
            ("rows", "Rows", "number", 4),
            ("width", "Tile width", "number", 240),
        ],
    ),
    "speed": dict(
        label="Video speed and audio pitch",
        fields=[
            ("speed", "Playback speed", "number", 1),
            ("pitch", "Audio pitch in semitones", "number", 0),
        ],
    ),
    "stabilise": dict(
        label="Video stabilisation",
        fields=[
            ("shake", "Shakiness (1–10)", "number", 5),
            ("smooth", "Smoothing frames", "number", 15),
        ],
    ),
    "diagnostics": dict(label="Decode diagnostics", fields=[]),
    "recover": dict(label="Attempt recovery to a new file", fields=[]),
    "compatibility": dict(label="Resolve compatibility report", fields=[]),
    "proxy": dict(
        label="Lightweight editing proxy",
        fields=[
            ("width", "Maximum proxy width", "number", 960),
            ("fps", "CFR frame rate", "select:24,25,30,50,60", "30"),
        ],
    ),
    "cfr": dict(
        label="Constant frame rate conversion",
        fields=[
            (
                "fps",
                "CFR frame rate",
                "select:24000/1001,24,25,30000/1001,30,50,60000/1001,60",
                "30",
            )
        ],
    ),
    "lut": dict(
        label="LUT before/after preview",
        fields=[
            ("extra", "Local .cube LUT path", "text", ""),
            ("time", "Preview seconds", "number", 0),
        ],
    ),
    "aspect": dict(
        label="Aspect ratio before/after preview",
        fields=[
            ("ratio", "Crop aspect ratio", "select:2.39,16/9,1,4/5,9/16", "9/16"),
            ("time", "Preview seconds", "number", 0),
        ],
    ),
    "beats": dict(
        label="Music beat/onset markers for Resolve",
        fields=[
            ("audioTrack", "Audio index", "number", 0),
            ("sensitivity", "Onset sensitivity multiplier", "number", 2.5),
            ("separation", "Minimum beat interval seconds", "number", 0.2),
        ],
    ),
    "lrc": dict(
        label="LRC to SRT",
        fields=[("tail", "Last lyric duration seconds", "number", 5)],
    ),
    "social": dict(
        label="iPhone / social export presets",
        fields=[
            ("preset", "Preset", "select:iphone,landscape,portrait,square", "iphone"),
            ("fps", "CFR frame rate", "select:24,25,30,60", "30"),
        ],
    ),
}

# Show hardware controls only for renderers that actually implement fallback.
_hardware = COMMON[1]
for _op in ("proxy", "cfr", "social", "speed", "stabilise", "recover"):
    FIELDS[_op]["fields"] = [*FIELDS[_op]["fields"], _hardware]
COMMON = COMMON[:1]


def home():
    root = (
        Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        / "media-tools/video"
    )
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def number(options, key, default, low, high):
    value = float(options.get(key, default))
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{key} must be {low} to {high}")
    return value


def file_stamp(path):
    p = Path(path).expanduser().resolve(strict=True)
    if not p.is_file():
        raise ValueError("Choose a regular file")
    stat = p.stat()
    return dict(
        path=str(p), stamp=[stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
    )


def review(d):
    operation = d["operation"]
    if operation not in FIELDS:
        raise ValueError("Unknown video operation")
    options = d.get("options", {})
    allowed = {f[0] for f in FIELDS[operation]["fields"] + COMMON}
    if set(options) - allowed:
        raise ValueError("Unknown operation option")
    source = file_stamp(d["path"])
    warnings = []
    if operation == "lrc":
        if Path(source["path"]).suffix.lower() != ".lrc":
            raise ValueError("Choose an LRC file")
    elif operation == "beats":
        import audio

        inspected = audio.inspect(source["path"])
        source.update(inspected, duration=float(inspected["format"].get("duration", 0)))
    else:
        try:
            source = media.probe(source["path"])
        except (sp.CalledProcessError, ValueError):
            if operation != "diagnostics":
                raise
            warnings.append(
                "Metadata probe failed; decode diagnostics will report available errors."
            )
    inputs = [source]
    if operation == "join":
        inputs += [
            media.probe(p.strip())
            for p in str(options.get("paths", "")).splitlines()
            if p.strip()
        ]
        if len(inputs) < 2:
            raise ValueError("Choose at least two videos")
        if len(inputs) > 100:
            raise ValueError("Join at most 100 inputs per operation")

        def signature(meta):
            return [
                (
                    s["codec_type"],
                    s["codec_name"],
                    s.get("width"),
                    s.get("height"),
                    s.get("sample_rate"),
                    s.get("channels"),
                    s.get("time_base"),
                )
                for s in meta["streams"]
            ]

        if any(signature(m) != signature(source) for m in inputs[1:]):
            raise ValueError(
                "Stream-copy joining requires matching stream layouts/codecs/dimensions/rates. Normalise inputs with FrameConvert first."
            )
    if operation in ("replace_audio", "embed_subtitle", "lut"):
        extra = file_stamp(options.get("extra", ""))
        if operation == "lut" and Path(extra["path"]).suffix.lower() != ".cube":
            raise ValueError("Choose a .cube LUT")
        inputs.append(extra)
    if operation == "compress":
        size = number(options, "size", 10, 0.05, 102400)
        audio = number(options, "audioK", 128, 32, 512)
        count = sum(s["codec_type"] == "audio" for s in source["streams"])
        bitrate = (
            size * 1048576 * 8 * 0.96 / source["duration"]
        ) - count * audio * 1000
        if bitrate < 64000:
            raise ValueError(
                "Target is too small for duration and selected audio bitrate; increase size or reduce audio bitrate."
            )
        warnings.append(
            "Two-pass CPU H.264; target includes all audio tracks and a muxing reserve. Export is refused if it cannot meet the size limit."
        )
    if operation in (
        "recover",
        "speed",
        "social",
        "proxy",
        "cfr",
        "compress",
        "stabilise",
    ):
        warnings.append(
            "Re-encodes the primary video and audio tracks. Subtitle/data/attachment streams are not included; originals remain untouched."
        )
    if operation == "recover":
        warnings.append(
            "Recovery can discard damaged packets/frames; it is an explicit best-effort new-file attempt, not a guarantee of restored content."
        )
    if operation == "beats":
        warnings.append(
            "Energy-onset heuristic: beat suggestions may include transients or miss soft beats. Review exported timestamps before importing markers."
        )
    if operation in ("gif", "webp"):
        warnings.append(
            "Video-only animation. Set a short range; a zero end defaults to five seconds."
        )
    if operation in ("lut", "aspect"):
        warnings.append(
            "Only generated still previews are written to the temporary cache; source media is unchanged."
        )
    output = media.safe_name(
        options.get("name") or Path(source["path"]).stem + " - " + operation
    )
    key = uuid.uuid4().hex
    plan = dict(
        id=key,
        operation=operation,
        options=options,
        inputs=inputs,
        name=output,
        warnings=warnings,
        created=time.time(),
    )
    (home() / (key + ".json")).write_text(json.dumps(plan))
    return dict(
        id=key,
        operation=FIELDS[operation]["label"],
        outputName=output,
        sources=[m["path"] for m in inputs],
        warnings=warnings,
        options=options,
    )


def load(key):
    if not re.fullmatch(r"[a-f0-9]{32}", str(key)):
        raise ValueError("Invalid reviewed video plan")
    plan = json.loads((home() / (key + ".json")).read_text())
    for meta in plan["inputs"]:
        media.unchanged(meta)
    return plan


def indices(value, count, label):
    if value == "all":
        return list(range(count))
    if value == "none":
        return []
    try:
        result = [int(n.strip()) for n in str(value).split(",")]
    except ValueError:
        raise ValueError("Invalid " + label + " indices") from None
    if len(set(result)) != len(result) or any(n < 0 or n >= count for n in result):
        raise ValueError("Missing or repeated " + label + " track")
    return result


def time_range(meta, options, short=False):
    start = number(options, "start", 0, 0, meta["duration"])
    end = number(options, "end", 0, 0, meta["duration"]) or (
        min(meta["duration"], start + 5) if short else meta["duration"]
    )
    if end <= start:
        raise ValueError("End must follow start")
    return start, end


def encode(args, filters, output, options, warnings, audio_filter=None, cwd=None):
    common = [*args, "-map", "0:V:0", "-map", "0:a?", "-map_metadata", "0"]
    audio = ["-c:a", "aac", "-b:a", "192k"]
    if audio_filter:
        audio += ["-af", audio_filter]
    cpu = [
        *common,
        *(["-vf", ",".join(filters)] if filters else []),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        *audio,
    ]
    if options.get("hardware"):
        devices = sorted(Path("/dev/dri").glob("renderD*"))
        if devices:
            gpu = [
                *common,
                "-vf",
                ",".join([*filters, "format=nv12", "hwupload"]),
                "-c:v",
                "h264_vaapi",
                "-qp",
                "22",
                *audio,
            ]
            try:
                media.run(
                    media.ffmpeg(["-vaapi_device", devices[0], *gpu, output]), cwd=cwd
                )
                return
            except ValueError:
                output.unlink(missing_ok=True)
                warnings.append("VA-API encode failed; CPU fallback used.")
        else:
            warnings.append("No VA-API render device; CPU fallback used.")
    media.run(media.ffmpeg([*cpu, output]), cwd=cwd)


def preview(plan, work):
    meta = plan["inputs"][0]
    options = plan["options"]
    operation = plan["operation"]
    source = meta["path"]
    seconds = number(options, "time", 0, 0, meta["duration"])
    root = work / "preview"
    root.mkdir()
    before = root / "before.png"
    after = root / "after.png"
    media.run(
        media.ffmpeg(
            [
                "-ss",
                seconds,
                "-i",
                source,
                "-frames:v",
                "1",
                "-vf",
                "scale=960:-2",
                before,
            ]
        )
    )
    if operation == "lut":
        shutil.copyfile(plan["inputs"][1]["path"], work / "look.cube")
        filters = "lut3d=file=look.cube,scale=960:-2"
    else:
        ratio = Fraction(str(options.get("ratio", "9/16")))
        if not 0.1 <= float(ratio) <= 5:
            raise ValueError("Invalid preview aspect")
        r = float(ratio)
        filters = (
            f"crop=trunc(min(iw\\,ih*{r})/2)*2:trunc(min(ih\\,iw/{r})/2)*2,scale=960:-2"
        )
    media.run(
        media.ffmpeg(
            ["-ss", seconds, "-i", source, "-frames:v", "1", "-vf", filters, after]
        ),
        cwd=work,
    )
    for item in plan["inputs"]:
        media.unchanged(item)
    token = uuid.uuid4().hex
    target = home() / token
    root.replace(target)
    return dict(
        output="",
        message="Before/after preview ready. No source changed.",
        assets=["/video/" + token + "/before.png", "/video/" + token + "/after.png"],
    )


def beats(meta, options, folder):
    track = int(number(options, "audioTrack", 0, 0, 100))
    sensitivity = number(options, "sensitivity", 2.5, 0.5, 20)
    separation = number(options, "separation", 0.2, 0.05, 5)
    window = 256
    rate = 11025
    history = deque(maxlen=32)
    previous = 0.0
    prior = -100.0
    times = []
    n = 0
    with sp.Popen(
        media.ffmpeg(
            [
                "-i",
                meta["path"],
                "-map",
                f"0:a:{track}",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(rate),
                "-f",
                "f32le",
                "-",
            ]
        ),
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
    ) as proc:
        while raw := proc.stdout.read(window * 4):
            values = array.array("f", raw)
            energy = math.sqrt(sum(v * v for v in values) / max(1, len(values)))
            flux = max(0, energy - previous)
            threshold = (
                max(0.004, statistics.median(history) * sensitivity)
                if history
                else 0.004
            )
            seconds = n / rate
            if flux > threshold and seconds - prior >= separation:
                times.append(seconds)
                prior = seconds
            history.append(flux)
            previous = energy
            n += len(values)
        if proc.wait():
            raise ValueError("Beat audio decoding failed or selected track missing")
    (folder / "beats.csv").write_text(
        "seconds,type\n" + "".join(f"{t:.6f},suggested beat\n" for t in times)
    )
    script = """-- Review beats.csv and place the matching source at timeline start first.
-- Uses documented Resolve AddMarker timeline offsets; does not delete markers.
local resolve = resolve or (bmd and bmd.scriptapp and bmd.scriptapp("Resolve"))
assert(resolve, "Run this script inside the Resolve scripting environment")
local timeline = resolve:GetProjectManager():GetCurrentProject():GetCurrentTimeline()
assert(timeline, "Open a timeline first")
local rate = tonumber(timeline:GetSetting("timelineFrameRate"))
assert(rate, "Could not read timeline frame rate")
local times = {TIMES}
for _, seconds in ipairs(times) do
  local offset = math.floor(seconds * rate + 0.5)
  timeline:AddMarker(offset, "Blue", "Suggested beat", "Review energy-onset suggestion", 1, "MediaScripts beat")
end
""".replace("TIMES", ",".join(f"{t:.6f}" for t in times))
    (folder / "resolve-beats.lua").write_text(script)
    return times


def lrc(plan, output):
    import music_lyrics

    path = Path(plan["inputs"][0]["path"])
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("LRC limit is 2 MiB")
    parsed = music_lyrics.validate(path.read_text(encoding="utf-8-sig"))
    lines = [r for r in parsed["lines"] if r["time"] is not None]
    if not lines:
        raise ValueError("No timed lyrics")
    tail = number(plan["options"], "tail", 5, 0.1, 3600)

    def stamp(t):
        ms = round(t * 1000)
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"

    output.write_text(
        "\n\n".join(
            f"{i + 1}\n{stamp(row['time'])} --> {stamp(lines[i + 1]['time'] if i + 1 < len(lines) else row['time'] + tail)}\n{row['text']}"
            for i, row in enumerate(lines)
        )
        + "\n",
        encoding="utf8",
    )


def process(d, work, report):
    plan = load(d["id"])
    op = plan["operation"]
    o = plan["options"]
    meta = plan["inputs"][0]
    source = meta["path"]
    warnings = plan["warnings"][:]
    if op in ("lut", "aspect"):
        return preview(plan, work)
    folder = work / plan["name"]
    folder.mkdir()
    output = folder / (plan["name"] + ".mkv")
    video_outputs = []
    if op == "lrc":
        output = folder / (plan["name"] + ".srt")
        lrc(plan, output)
    elif op in ("diagnostics", "compatibility"):
        result = dict(source=source, streams=meta.get("streams", []), warnings=warnings)
        if op == "diagnostics":
            log = folder / "decode.log"
            with log.open("wb") as f:
                check = sp.run(
                    media.ffmpeg(
                        [
                            "-xerror",
                            "-i",
                            source,
                            "-map",
                            "0:V:0",
                            "-map",
                            "0:a?",
                            "-f",
                            "null",
                            "-",
                        ]
                    ),
                    stdout=sp.DEVNULL,
                    stderr=f,
                )
            result.update(exitCode=check.returncode, decodable=check.returncode == 0)
        else:
            v = meta["video"]
            audio = [
                s["codec_name"] for s in meta["streams"] if s["codec_type"] == "audio"
            ]
            result.update(
                codec=v["codec_name"],
                pixelFormat=v.get("pix_fmt"),
                audio=audio,
                container=meta["format"].get("format_name"),
                recommendation="Use Resolve Converter DNxHR/ProRes with PCM for conservative Linux editing compatibility. H.264/H.265/AAC support depends on Resolve edition, OS and hardware; actual import is required.",
                frameRate=v.get("avg_frame_rate"),
                nominalRate=v.get("r_frame_rate"),
            )
            # Reuse the existing Resolve option builder rather than invent a second policy.
            sys.path.insert(
                0, str(Path(__file__).resolve().parents[1] / "frameconvert")
            )
            from resolve_options import build

            ext, args, count = build(
                Path(source),
                dict(tracks=audio),
                dict(
                    container="mov",
                    video="dnxhr_hq",
                    audio="pcm_s16le",
                    track="all",
                    sample="48000",
                    subs=False,
                ),
            )
            result["suggestedSettings"] = dict(
                container=ext,
                video="dnxhr_hq",
                audio="pcm_s16le",
                track="all",
                sample="48000",
            )
        (folder / "report.json").write_text(json.dumps(result, indent=2))
    elif op == "beats":
        beats(meta, o, folder)
    elif op == "join":
        listing = work / "join.txt"
        listing.write_text(
            "".join(
                "file '" + m["path"].replace("'", "'\\''") + "'\n"
                for m in plan["inputs"]
            )
        )
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    listing,
                    "-map",
                    "0",
                    "-c",
                    "copy",
                    output,
                ]
            )
        )
        video_outputs.append(output)
    elif op == "remux":
        ext = o.get("container", "mkv")
        if ext not in ("mkv", "mp4", "mov", "webm"):
            raise ValueError("Unsupported remux container")
        output = output.with_suffix("." + ext)
        media.run(
            media.ffmpeg(
                [
                    "-i",
                    source,
                    "-map",
                    "0",
                    "-map_metadata",
                    "0",
                    "-map_chapters",
                    "0",
                    "-c",
                    "copy",
                    output,
                ]
            )
        )
        video_outputs.append(output)
    elif op == "tracks":
        audios = [s for s in meta["streams"] if s["codec_type"] == "audio"]
        subs = [s for s in meta["streams"] if s["codec_type"] == "subtitle"]
        audio = indices(o.get("audio", "all"), len(audios), "audio")
        subtitles = indices(o.get("subtitles", "all"), len(subs), "subtitle")
        args = ["-i", source, "-map", "0:V:0"]
        for i in audio:
            args += ["-map", f"0:a:{i}"]
        for i in subtitles:
            args += ["-map", f"0:s:{i}"]
        args += ["-map", "0:t?", "-c", "copy", "-map_metadata", "0"]
        language = o.get("language", "")
        if language and not re.fullmatch("[A-Za-z]{3}", language):
            raise ValueError("Use a three-letter language code")
        if language:
            for i in range(len(audio)):
                args += [f"-metadata:s:a:{i}", "language=" + language]
        default = int(number(o, "defaultAudio", -1, -1, max(-1, len(audio) - 1)))
        if default >= 0:
            for i in range(len(audio)):
                args += [f"-disposition:a:{i}", "default" if i == default else "0"]
        media.run(media.ffmpeg([*args, output]))
        video_outputs.append(output)
    elif op == "replace_audio":
        args = [
            "-i",
            source,
            "-i",
            plan["inputs"][1]["path"],
            "-map",
            "0",
            "-map",
            "-0:a",
        ]
        if o.get("keepAudio"):
            args += ["-map", "0:a?"]
        args += ["-map", "1:a", "-c", "copy", "-t", meta["duration"]]
        media.run(media.ffmpeg([*args, output]))
        video_outputs.append(output)
    elif op == "embed_subtitle":
        lang = str(o.get("language", "eng"))
        if not re.fullmatch("[A-Za-z]{3}", lang):
            raise ValueError("Use a three-letter subtitle language")
        index = sum(s["codec_type"] == "subtitle" for s in meta["streams"])
        media.run(
            media.ffmpeg(
                [
                    "-i",
                    source,
                    "-i",
                    plan["inputs"][1]["path"],
                    "-map",
                    "0",
                    "-map",
                    "1:0",
                    "-c",
                    "copy",
                    f"-metadata:s:s:{index}",
                    "language=" + lang,
                    output,
                ]
            )
        )
        video_outputs.append(output)
    elif op == "extract_subtitle":
        index = int(number(o, "subtitle", 0, 0, 100))
        fmt = o.get("format", "srt")
        if fmt not in ("srt", "ass", "copy"):
            raise ValueError("Unsupported subtitle output")
        streams = [s for s in meta["streams"] if s["codec_type"] == "subtitle"]
        if index >= len(streams):
            raise ValueError("Missing subtitle track")
        ext = (
            {
                "hdmv_pgs_subtitle": "sup",
                "dvd_subtitle": "sub",
                "ass": "ass",
                "subrip": "srt",
                "webvtt": "vtt",
            }.get(streams[index]["codec_name"])
            if fmt == "copy"
            else fmt
        )
        if not ext:
            raise ValueError("Unsupported copy subtitle container")
        output = folder / (plan["name"] + "." + ext)
        media.run(
            media.ffmpeg(
                [
                    "-i",
                    source,
                    "-map",
                    f"0:s:{index}",
                    "-c:s",
                    "copy" if fmt == "copy" else fmt,
                    output,
                ]
            )
        )
    elif op == "frames":
        start, end = time_range(meta, o)
        interval = number(o, "interval", 1, 0.001, 3600)
        count = int(number(o, "count", 100, 1, 1000))
        media.run(
            media.ffmpeg(
                [
                    "-ss",
                    start,
                    "-i",
                    source,
                    "-t",
                    end - start,
                    "-vf",
                    f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})'",
                    "-frames:v",
                    count,
                    "-fps_mode",
                    "vfr",
                    folder / "frame-%06d.png",
                ]
            )
        )
    elif op in ("gif", "webp"):
        start, end = time_range(meta, o, True)
        width = int(number(o, "width", 640, 16, 1920))
        fps = number(o, "fps", 12, 1, 60)
        if end - start > 120:
            raise ValueError(
                "Animation limit is 120 seconds; use ordinary video for longer clips"
            )
        filters = f"fps={fps},scale=w='min({width},iw)':h=-2"
        output = folder / (plan["name"] + "." + op)
        args = ["-ss", start, "-i", source, "-t", end - start, "-an"]
        if op == "gif":
            args += [
                "-filter_complex",
                filters + ",split[a][b];[a]palettegen[p];[b][p]paletteuse",
                "-loop",
                "0",
            ]
        else:
            args += [
                "-vf",
                filters,
                "-c:v",
                "libwebp_anim",
                "-quality",
                "75",
                "-loop",
                "0",
            ]
        media.run(media.ffmpeg([*args, output]))
    elif op == "contact":
        start, end = time_range(meta, o)
        columns = int(number(o, "columns", 4, 1, 12))
        rows = int(number(o, "rows", 4, 1, 12))
        width = int(number(o, "width", 240, 32, 640))
        output = folder / (plan["name"] + ".jpg")
        media.run(
            media.ffmpeg(
                [
                    "-ss",
                    start,
                    "-i",
                    source,
                    "-t",
                    end - start,
                    "-vf",
                    f"fps={columns * rows / (end - start)},scale={width}:-2,tile={columns}x{rows}",
                    "-frames:v",
                    "1",
                    output,
                ]
            )
        )
    elif op == "compress":
        limit = int(number(o, "size", 10, 0.05, 102400) * 1048576)
        audio = number(o, "audioK", 128, 32, 512)
        count = sum(s["codec_type"] == "audio" for s in meta["streams"])
        bitrate = int(limit * 8 * 0.96 / meta["duration"] - audio * 1000 * count)
        output = folder / (plan["name"] + ".mp4")
        for attempt in range(2):
            for pass_number in (1, 2):
                args = [
                    "-i",
                    source,
                    "-map",
                    "0:V:0",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-pix_fmt",
                    "yuv420p",
                    "-b:v",
                    str(bitrate),
                    "-pass",
                    str(pass_number),
                    "-passlogfile",
                    str(work / "pass"),
                ]
                if pass_number == 1:
                    args += ["-an", "-f", "null", "-"]
                else:
                    args += [
                        "-map",
                        "0:a?",
                        "-c:a",
                        "aac",
                        "-b:a",
                        f"{audio}k",
                        "-movflags",
                        "+faststart",
                        str(output),
                    ]
                media.run(media.ffmpeg(args))
                report(25 + pass_number * 25)
            if output.stat().st_size <= limit:
                break
            measured = output.stat().st_size
            output.unlink()
            bitrate = int(bitrate * limit / measured * 0.94)
        if not output.exists() or output.stat().st_size > limit:
            raise ValueError(
                "Target size could not be met. Increase the target size; source is unchanged."
            )
        video_outputs.append(output)
    else:
        args = ["-i", source]
        filters = []
        audio_filter = None
        if op == "speed":
            speed = number(o, "speed", 1, 0.1, 8)
            pitch = number(o, "pitch", 0, -24, 24)
            filters = [f"setpts=(PTS-STARTPTS)/{speed}"]
            audio_filter = f"rubberband=tempo={speed}:pitch={2 ** (pitch / 12)}"
        elif op == "stabilise":
            shake = int(number(o, "shake", 5, 1, 10))
            smooth = int(number(o, "smooth", 15, 0, 100))
            media.run(
                media.ffmpeg(
                    [
                        "-i",
                        source,
                        "-vf",
                        f"vidstabdetect=shakiness={shake}:result=motion.trf",
                        "-an",
                        "-f",
                        "null",
                        "-",
                    ]
                ),
                cwd=work,
            )
            filters = [f"vidstabtransform=input=motion.trf:smoothing={smooth}"]
        elif op == "recover":
            args = [
                "-fflags",
                "+genpts+discardcorrupt",
                "-err_detect",
                "ignore_err",
                "-i",
                source,
            ]
        elif op in ("proxy", "cfr", "social"):
            fps = str(o.get("fps", "30"))
            if fps not in (
                "24000/1001",
                "24",
                "25",
                "30000/1001",
                "30",
                "50",
                "60000/1001",
                "60",
            ):
                raise ValueError("Unsupported CFR rate")
            filters = ["fps=" + fps]
            if op == "proxy":
                filters += [
                    f"scale=w='min({int(number(o, 'width', 960, 160, 1920))},iw)':h=-2"
                ]
            if op == "social":
                preset = o.get("preset", "iphone")
                if preset not in ("iphone", "landscape", "portrait", "square"):
                    raise ValueError("Unknown social preset")
                w, h = (
                    (1080, 1920)
                    if preset == "portrait"
                    else (1080, 1080)
                    if preset == "square"
                    else (1920, 1080)
                )
                filters += [
                    f"scale={w}:{h}:force_original_aspect_ratio=decrease",
                    f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2",
                    "setsar=1",
                ]
                output = output.with_suffix(".mp4")
        else:
            raise ValueError("Operation has no renderer")
        encode(args, filters, output, o, warnings, audio_filter, cwd=work)
        video_outputs.append(output)
    for path in video_outputs:
        media.decode(path)
    if op == "gif":
        media.decode(output)
    if op == "webp":
        media.run(["magick", "identify", str(output)])
    if op in ("frames", "contact"):
        images = list(folder.glob("*.png" if op == "frames" else "*.jpg"))
        if not images:
            raise ValueError("No images produced in the selected interval")
        for image in images:
            media.run(["magick", "identify", image])
    for item in plan["inputs"]:
        media.unchanged(item)
    manifest = dict(
        operation=op,
        sources=[m["path"] for m in plan["inputs"]],
        sourceStamps=[m["stamp"] for m in plan["inputs"]],
        options=o,
        warnings=warnings,
        files=[p.name for p in folder.iterdir() if p.is_file()],
    )
    (folder / "operation.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False)
    )
    report(100)
    return dict(
        files=[
            p.name
            for p in folder.iterdir()
            if p.suffix.lower()
            in (".mkv", ".mp4", ".mov", ".webm", ".gif", ".webp", ".png", ".jpg")
        ],
        output=str(folder),
        message=FIELDS[op]["label"]
        + " completed to a new output folder. "
        + " ".join(warnings),
    )


def api(d):
    if d["action"] == "schema":
        return dict(operations=FIELDS, common=COMMON)
    if d["action"] == "probe":
        try:
            return media.probe(d["path"])
        except ValueError:
            import audio

            meta = audio.inspect(d["path"])
            return dict(meta, duration=float(meta["format"].get("duration", 0)))
    if d["action"] == "review":
        return review(d)
    raise ValueError("Unknown video action")


def serve(req, endpoint):
    bits = endpoint.split("/")
    if (
        len(bits) != 2
        or not re.fullmatch(r"[a-f0-9]{32}", bits[0])
        or bits[1] not in ("before.png", "after.png")
    ):
        return req.send_error(404)
    path = home() / bits[0] / bits[1]
    if path.is_file():
        os.utime(path, None)
    return media.serve_file(req, path, "image/png")


def cleanup(days=7, active=()):
    cutoff = time.time() - max(1, int(days)) * 86400
    for path in home().iterdir():
        if path.is_symlink():
            continue
        if (
            path.is_file()
            and re.fullmatch(r"[a-f0-9]{32}\.json", path.name)
            and path.stat().st_mtime < cutoff
            and path.stem not in active
        ):
            path.unlink()
        elif path.is_dir() and re.fullmatch(r"[a-f0-9]{32}", path.name):
            files = list(path.iterdir())
            if files and all(p.is_file() and p.stat().st_mtime < cutoff for p in files):
                shutil.rmtree(path)
