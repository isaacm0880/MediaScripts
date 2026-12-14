"""Bounded FFmpeg processes and read-only video metadata shared by Phase 5 tools."""

import hashlib
import json
import math
from pathlib import Path
import re
import subprocess as sp
import tempfile


def run(args, *, output=None, cwd=None):
    # Diagnostics are spooled to disk, never retained unbounded in RAM.
    with tempfile.TemporaryFile() as log:
        result = sp.run(
            [str(a) for a in args],
            stdin=sp.DEVNULL,
            stdout=output or log,
            stderr=log,
            cwd=cwd,
        )
        if result.returncode:
            log.seek(0, 2)
            log.seek(max(0, log.tell() - 4000))
            raise ValueError(
                log.read().decode(errors="replace") or "Media process failed"
            )


def probe(path):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Select a video file")
    data = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    video = next(
        (
            s
            for s in data["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not video:
        raise ValueError("No video stream")
    duration = float(data["format"].get("duration") or video.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video duration is unavailable")
    stat = path.stat()
    return dict(
        path=str(path),
        stamp=[stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns],
        duration=duration,
        video=video,
        streams=data["streams"],
        format=data["format"],
    )


def unchanged(meta):
    p = Path(meta["path"])
    stat = p.stat()
    if [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns] != meta["stamp"]:
        raise ValueError(
            "Source changed. Create a new project/review before continuing."
        )


def safe_name(text):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text)).strip(" .")
    if (
        not value
        or value in (".", "..")
        or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", value)
    ):
        raise ValueError("Choose a portable filename")
    return value[:180]


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ffmpeg(args):
    args = list(args)
    return [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-threads",
        "2",
        "-filter_threads",
        "2",
        "-filter_complex_threads",
        "2",
        *args[:-1],
        "-threads",
        "2",
        args[-1],
    ]


def decode(path, expected_frames=None):
    # Count presentation frames while performing the required strict decode,
    # without retaining decoded frames or a second full-media pass.
    args = ffmpeg(
        [
            "-xerror",
            "-i",
            path,
            "-map",
            "0:v?",
            "-map",
            "0:a?",
            "-progress",
            "pipe:1",
            "-f",
            "null",
            "-",
        ]
    )
    count = 0
    with (
        tempfile.TemporaryFile() as log,
        sp.Popen([str(a) for a in args], stdout=sp.PIPE, stderr=log, text=True) as proc,
    ):
        for line in proc.stdout:
            if line.startswith("frame="):
                count = int(line.split("=", 1)[1])
        if proc.wait():
            log.seek(0, 2)
            log.seek(max(0, log.tell() - 3000))
            raise ValueError(
                log.read().decode(errors="replace") or "Output decode failed"
            )
    if expected_frames is not None and count != expected_frames:
        raise ValueError(
            f"Output frame verification failed ({count} vs {expected_frames}). Use accurate mode; no output published."
        )
    return count


def serve_file(req, path, mime):
    try:
        f = Path(path).open("rb")
    except OSError:
        return req.send_error(404)
    with f:
        size = f.seek(0, 2)
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", req.headers.get("Range", ""))
        start, end = (
            (int(match[1]), min(size - 1, int(match[2] or size - 1)))
            if match
            else (0, size - 1)
        )
        if not 0 <= start <= end < size:
            return req.send_error(416)
        req.send_response(206 if match else 200)
        req.send_header("Content-Type", mime)
        req.send_header("Accept-Ranges", "bytes")
        req.send_header("Content-Length", str(end - start + 1))
        req.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if match:
            req.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        req.end_headers()
        f.seek(start)
        try:
            while start <= end:
                chunk = f.read(min(65536, end - start + 1))
                if not chunk:
                    break
                req.wfile.write(chunk)
                start += len(chunk)
        except (BrokenPipeError, ConnectionError):
            pass
