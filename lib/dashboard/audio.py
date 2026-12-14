"""Track inspection, audition and single-track export."""

import base64
import json
import subprocess as sp
import tempfile

FORMATS = {
    "mp3": ("mp3", "libmp3lame"),
    "wav": ("wav", "pcm_s16le"),
    "flac": ("flac", "flac"),
    "aac": ("m4a", "aac"),
    "opus": ("opus", "libopus"),
}


def inspect(path):
    raw = sp.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
    )
    if raw.returncode:
        raise ValueError(raw.stderr.decode(errors="replace")[-800:])
    meta = json.loads(raw.stdout)
    if not meta["streams"]:
        raise ValueError("No audio tracks found.")
    return meta


def tracks(path):
    labels = []
    for i, stream in enumerate(inspect(path)["streams"]):
        tags = stream.get("tags", {})
        labels.append(
            " · ".join(
                filter(
                    None,
                    [
                        str(i + 1),
                        stream["codec_name"],
                        str(stream["channels"]) + " ch",
                        tags.get("language"),
                        tags.get("title"),
                    ],
                )
            )
        )
    return dict(tracks=labels)


def process(path, data, work=None, report=None):
    meta = inspect(path)
    index = int(data["track"])
    if not 0 <= index < len(meta["streams"]):
        raise ValueError("Selected audio track is missing.")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", f"0:a:{index}"]
    if work is None:
        sample = sp.check_output(
            cmd + ["-t", "15", "-ac", "2", "-ar", "44100", "-f", "wav", "-"]
        )
        return dict(src="data:audio/wav;base64," + base64.b64encode(sample).decode())
    fmt = data["format"]
    if fmt == "copy":
        codec = meta["streams"][index]["codec_name"]
        ext = {
            "aac": "m4a",
            "opus": "opus",
            "mp3": "mp3",
            "flac": "flac",
            "vorbis": "ogg",
            "alac": "m4a",
            "pcm_s16le": "wav",
            "pcm_s24le": "wav",
        }.get(codec, "mka")
        cmd += ["-c:a", "copy"]
    else:
        ext, encoder = FORMATS[fmt]
        cmd += ["-c:a", encoder]
        if fmt in ("aac", "mp3", "opus"):
            bitrate = int(data["bitrate"])
            if bitrate not in (64, 96, 128, 160, 192, 256, 320):
                raise ValueError("Invalid bitrate.")
            cmd += ["-b:a", f"{bitrate}k"]
        for key, flag, choices in [
            ("channels", "-ac", (1, 2)),
            ("rate", "-ar", (44100, 48000, 96000)),
        ]:
            if data[key] != "source":
                value = int(data[key])
                if value not in choices or (
                    fmt == "opus" and key == "rate" and value != 48000
                ):
                    raise ValueError(
                        "Unsupported channel count or sample rate. Use 48 kHz for Opus."
                    )
                cmd += [flag, str(value)]
    cmd += ["-map_metadata", "0" if data["metadata"] else "-1"]
    if not data["metadata"]:
        cmd += ["-map_metadata:s:a", "-1"]
    target = work / (path.stem + "-audio." + ext)
    duration = float(meta["format"].get("duration", 0))
    return encode(cmd, target, duration, report)


def encode(cmd, target, duration, report):
    with tempfile.TemporaryFile() as log:
        with sp.Popen(
            cmd + ["-progress", "pipe:1", str(target)],
            stdout=sp.PIPE,
            stderr=log,
            text=True,
        ) as proc:
            for line in proc.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration and report:
                    report(min(99, int(int(value) / 10000 / duration)))
        if proc.returncode:
            log.seek(max(0, log.tell() - 900))
            raise ValueError(
                log.read().decode(errors="replace") or "Audio export failed."
            )
    inspect(target)
    return dict(output=str(target))
