"""Render first-frame still images. Previews use the same export path."""

import base64
from pathlib import Path
import subprocess as sp
import tempfile

import system_info


def run(*args):
    proc = sp.run(args, capture_output=True, stdin=sp.DEVNULL)
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace")[-800:] or "Image processing failed.")
    return proc.stdout


def render(tool, path, data, work, report=lambda value: None):
    if tool == "background":
        model = system_info.model()
        if not model:
            raise ValueError("U²-Net missing. Supply u2net.onnx in ~/.u2net or U2NET_HOME.")
        target = work / (path.stem + "-transparent.png")
        report(5)
        run(system_info.ai_python(), Path(__file__).with_name("mask.py"), model, path, target)
        report(95)
        return target
    ext = data["format"]
    if ext not in ("jpg", "webp", "png", "avif", "tiff", "bmp", "gif"):
        raise ValueError("Unsupported format.")
    width, height = (int(data.get(k) or 0) for k in ("width", "height"))
    quality, limit = int(data["quality"]), int(data.get("limit") or 0) * 1024
    if not (0 <= width <= 16384 and 0 <= height <= 16384 and 1 <= quality <= 100 and limit >= 0):
        raise ValueError("Use dimensions up to 16384, quality 1–100 and a nonnegative size.")
    target = work / (path.stem + "-converted." + ext)
    source = path
    if ext == "png" and data.get("native"):
        # Reuse the original content-aware converter, including GIMP's visible composite.
        native = work / "native"
        native.mkdir()
        run("bash", Path(__file__).resolve().parents[2] / "bin/image-to-png",
            "--out-dir", native, "--", path)
        converted = list(native.glob("*.png"))
        if converted:
            source = converted[0]
        elif run("file", "--brief", "--mime-type", path).strip() != b"image/png":
            raise ValueError("PNG converter produced no image.")
    cmd = ["magick", str(source) + "[0]", "-auto-orient"]
    if width or height:
        exact = "!" if width and height and not data["lock"] else ""
        cmd += ["-resize", f"{width or ''}x{height or ''}{exact}"]
    if ext == "jpg":
        cmd += ["-background", "white", "-alpha", "remove", "-alpha", "off"]
    if data.get("strip"):
        cmd.append("-strip")
    if limit and ext not in ("jpg", "webp", "avif"):
        raise ValueError("Target size requires JPEG, WebP or AVIF.")
    low, high, best = 1, quality, None
    for attempt in range(9):
        q = quality if not attempt else (low + high) // 2
        report(5 + attempt * 10)
        run(*cmd, "-quality", str(q), target)
        if not limit or target.stat().st_size <= limit:
            if q == quality:
                return target
            best, low = q, q + 1
        else:
            high = q - 1
        if low > high:
            break
    if best is None:
        raise ValueError("Target too small. Reduce dimensions or increase the size limit.")
    run(*cmd, "-quality", str(best), target)
    if target.stat().st_size > limit:
        raise ValueError("Encoded image exceeds target.")
    return target


def preview(tool, path, data):
    def thumbnail(source):
        raw = run("magick", str(source) + "[0]", "-auto-orient", "-thumbnail", "900x900>", "png:-")
        return "data:image/png;base64," + base64.b64encode(raw).decode()

    with tempfile.TemporaryDirectory() as folder:
        out = render(tool, path, data, Path(folder))
        return dict(
            before=thumbnail(out if data.get("native") and path.suffix.lower() == ".xcf" else path),
            after=thumbnail(out),
            size=out.stat().st_size,
            dimensions=run("magick", "identify", "-format", "%wx%h", out).decode(),
        )
