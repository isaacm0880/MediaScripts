"""Render first-frame still images. Previews use the same export path."""

import base64
import math
import re
from pathlib import Path
import subprocess as sp
import tempfile

import system_info


def run(*args):
    proc = sp.run(args, capture_output=True, stdin=sp.DEVNULL)
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace")[-800:] or "Image processing failed.")
    return proc.stdout


def source_info(path, data, *, preview=False):
    """Sample oriented sRGB source pixels, never a resampled browser thumbnail."""
    raw = run('magick', str(path)+'[0]', '-auto-orient', '-format', '%w %h', 'info:')
    width, height = map(int, raw.split())
    try:
        x, y = (float(data.get(k,0)) for k in ('x','y'))
    except (TypeError,ValueError):
        raise ValueError('Choose a point inside the image.') from None
    if not all(math.isfinite(v) and 0 <= v <= 1 for v in (x,y)):
        raise ValueError('Choose a point inside the image.')
    px, py = min(width-1,int(x*width)), min(height-1,int(y*height))
    rgba = run('magick', str(path)+'[0]', '-auto-orient', '-colorspace', 'sRGB', '-alpha', 'on',
               '-crop', f'1x1+{px}+{py}', '+repage', '-depth', '8', 'rgba:-')
    if len(rgba) != 4:
        raise ValueError('Could not sample this image.')
    result = dict(width=width,height=height,x=x,y=y,pixelX=px,pixelY=py,
                  colour='#'+rgba[:3].hex(),alpha=rgba[3])
    if preview:
        result['before'] = thumbnail(path)
    return result


def colour_remove(path, data, target, work):
    colour = data.get('colour','#ffffff')
    if not isinstance(colour,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',colour):
        raise ValueError('Enter a colour as #RRGGBB.')
    try:
        tolerance = float(data.get('tolerance',10))
        feather = float(data.get('feather',0))
    except (TypeError,ValueError):
        raise ValueError('Use tolerance 0–100% and feathering 0–50 pixels.') from None
    if not math.isfinite(tolerance) or not math.isfinite(feather) or not (0 <= tolerance <= 100 and 0 <= feather <= 50):
        raise ValueError('Use tolerance 0–100% and feathering 0–50 pixels.')
    scope = data.get('scope','contiguous')
    if scope not in ('contiguous','global'):
        raise ValueError('Choose contiguous or global colour removal.')
    source, mask, alpha = (work/name for name in ('source.png','mask.png','alpha.png'))
    run('magick',str(path)+'[0]','-auto-orient','-colorspace','sRGB',source)
    # Ignore source alpha for selection; multiply it back in only after feathering.
    run('magick',source,'-alpha','off','-fuzz',f'{tolerance}%',
        '-transparent',colour,'-alpha','extract',mask)
    if scope == 'contiguous':
        point = source_info(source,data)
        px, py = point['pixelX'],point['pixelY']
        selected = run('magick',mask,'-crop',f'1x1+{px}+{py}','+repage','-depth','8','gray:-')
        if selected != bytes([0]):
            raise ValueError('The selected point does not match this colour. Click another point, increase tolerance, or use global removal.')
        # Red is a sentinel absent from the binary mask; disconnected matches stay opaque.
        run('magick',mask,'-colorspace','sRGB','-alpha','off','-fuzz','0',
            '-fill','#ff0000','-draw',f'color {px},{py} floodfill',
            '-transparent','#ff0000','-alpha','extract',mask)
    if feather:
        run('magick',mask,'-blur',f'0x{feather}',mask)
    run('magick',source,'-alpha','extract',mask,'-compose','Multiply','-composite',alpha)
    run('magick',source,alpha,'-alpha','off','-compose','CopyOpacity','-composite',target)


def render(tool, path, data, work, report=lambda value: None):
    if tool == "background":
        method = data.get('method','ai')
        if method not in ('ai','colour'):
            raise ValueError('Choose AI or colour-based background removal.')
        if method == 'colour':
            target = work / (path.stem + '-transparent.png')
            report(5)
            with tempfile.TemporaryDirectory(dir=work) as folder:
                colour_remove(path,data,target,Path(folder))
            report(95)
            return target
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


def thumbnail(source):
    raw = run("magick", str(source) + "[0]", "-auto-orient", "-thumbnail", "900x900>", "png:-")
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def preview(tool, path, data):
    with tempfile.TemporaryDirectory() as folder:
        out = render(tool, path, data, Path(folder))
        return dict(
            before=thumbnail(next((Path(folder) / "native").glob("*.png"), path)),
            after=thumbnail(out),
            size=out.stat().st_size,
            dimensions=run("magick", "identify", "-format", "%wx%h", out).decode(),
        )
