"""Artwork inventory, immutable preview assets and explicit per-image edits."""

import base64
from collections import Counter
import hashlib
from pathlib import Path
import re
import subprocess as sp
import tempfile

TYPES = {
    3: "Front cover",
    4: "Back cover",
    6: "Disc",
    5: "Booklet",
    8: "Artist",
    0: "Other",
}
LIMIT = 20 * 1024 * 1024


def pictures(path):
    import mutagen
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4Tags
    from mutagen.flac import Picture

    raw = mutagen.File(path)
    tags = raw.tags
    if isinstance(tags, ID3):
        pics = [
            dict(data=p.data, mime=p.mime, type=int(p.type), description=p.desc)
            for p in tags.getall("APIC")
        ]
    elif isinstance(tags, MP4Tags):
        pics = [
            dict(
                data=bytes(p),
                mime="image/png" if p.imageformat == 14 else "image/jpeg",
                type=3,
                description="",
            )
            for p in tags.get("covr", [])
        ]
    else:
        frames = getattr(raw, "pictures", None)
        if frames is None:
            frames = [
                Picture(base64.b64decode(p))
                for p in (tags or {}).get("metadata_block_picture", [])
            ]
        pics = [
            dict(
                data=p.data,
                mime=p.mime,
                type=int(p.type),
                description=p.desc,
                width=p.width,
                height=p.height,
                depth=p.depth,
                colors=p.colors,
            )
            for p in frames
        ]
    seen = Counter()
    for pic in pics:
        digest = hashlib.sha256(pic["data"]).hexdigest()
        pic["id"] = digest + "@" + str(seen[digest])
        seen[digest] += 1
    return pics


def info(data):
    if len(data) > LIMIT:
        raise ValueError("Maximum artwork size is 20 MiB")
    if not (
        data.startswith((b"\xff\xd8", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a"))
        or data.startswith(b"RIFF")
        and data[8:12] == b"WEBP"
    ):
        raise ValueError("Choose a JPEG, PNG, WebP or GIF image")
    with tempfile.NamedTemporaryFile() as f:
        f.write(data)
        f.flush()
        result = sp.run(
            ["magick", "identify", "-format", "%w %h %m", f.name + "[0]"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    width, height, fmt = int(result[0]), int(result[1]), result[2].upper()
    if width * height > 100_000_000:
        raise ValueError("Artwork exceeds 100 megapixels")
    return dict(
        width=width,
        height=height,
        format=fmt,
        mime="image/" + {"JPG": "jpeg", "JPEG": "jpeg"}.get(fmt, fmt.lower()),
        bytes=len(data),
        dimensions=f"{width}x{height}",
    )


def store(data):
    import music

    meta = info(data)
    key = hashlib.sha256(data).hexdigest()
    folder = music.home() / "art-assets"
    folder.mkdir(exist_ok=True)
    path = folder / key
    try:
        with path.open("xb") as f:
            f.write(data)
    except FileExistsError:
        pass
    return dict(asset=key, **meta)


def asset(key):
    import music

    if not re.fullmatch("[a-f0-9]{64}", str(key)):
        raise ValueError("Invalid artwork asset")
    data = (music.home() / "art-assets" / key).read_bytes()
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError("Artwork preview asset changed")
    return data


def data_url(data, mime):
    return "data:" + mime + ";base64," + base64.b64encode(data).decode()


def prepare(request):
    data = (
        asset(request["asset"])
        if request.get("asset")
        else base64.b64decode(request["data"], validate=True)
    )
    meta = info(data)
    fmt = str(request.get("format") or "original").lower()
    width = int(request.get("width") or 0)
    quality = int(request.get("quality") or 90)
    crop = request.get("crop")
    if (
        fmt not in ("original", "jpeg", "jpg", "png", "webp")
        or not 0 <= width <= 12000
        or not 1 <= quality <= 100
    ):
        raise ValueError("Invalid artwork format, dimensions or quality")
    if crop or width or fmt != "original" or request.get("quality"):
        output = {"original": meta["format"].lower(), "jpg": "jpeg"}.get(fmt, fmt)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            out = Path(tmp) / ("image." + output)
            src.write_bytes(data)
            cmd = ["magick", str(src) + "[0]", "-auto-orient"]
            if crop:
                # Inspect oriented dimensions before calculating the framing window.
                shape = (
                    sp.check_output(cmd + ["-format", "%w %h", "info:"])
                    .decode()
                    .split()
                )
                w, h = map(int, shape)
                x = float(crop.get("x", 0.5))
                y = float(crop.get("y", 0.5))
                zoom = float(crop.get("zoom", 1))
                if not (0 <= x <= 1 and 0 <= y <= 1 and 1 <= zoom <= 20):
                    raise ValueError("Invalid crop framing")
                side = max(1, int(min(w, h) / zoom))
                left = round((w - side) * x)
                top = round((h - side) * y)
                cmd += ["-crop", f"{side}x{side}+{left}+{top}", "+repage"]
            if width:
                cmd += ["-thumbnail", f"{width}x{width}>"]
            if output == "jpeg":
                cmd += ["-background", "white", "-alpha", "remove"]
            cmd += ["-quality", str(quality), str(out)]
            sp.run(cmd, capture_output=True, check=True)
            data = out.read_bytes()
    result = store(data)
    return dict(**result, src=data_url(thumbnail_bytes(data), "image/png"))


def thumbnail_bytes(data):
    with tempfile.NamedTemporaryFile() as f:
        f.write(data)
        f.flush()
        return sp.check_output(
            ["magick", f.name + "[0]", "-thumbnail", "250x250>", "png:-"]
        )


def view(path, thumbnail=False):
    out = []
    for pic in pictures(path):
        meta = store(pic["data"])
        data = pic["data"]
        mime = pic["mime"]
        if thumbnail:
            data = thumbnail_bytes(data)
            mime = "image/png"
        out.append(
            dict(
                **meta,
                id=pic["id"],
                type=pic["type"],
                description=pic.get("description", ""),
                source="Embedded: " + str(path),
                src=data_url(data, mime),
            )
        )
    return out


def resolve(pics, request):
    pics = [dict(p) for p in pics]
    if "operations" not in request:
        pics = [] if request.get("replace") else pics
        if request.get("remove"):
            return pics
        preview = prepare(request)
        request = dict(
            operations=[
                dict(op="add", asset=preview["asset"], type=int(request.get("type", 3)))
            ]
        )
    for op in request.get("operations", []):
        kind = op["op"]
        if kind == "clear":
            pics = []
            continue
        if kind in ("add", "replace_type", "replace"):
            data = asset(op["asset"])
            meta = info(data)
            pic = dict(
                id=op.get("newId", "new:" + op["asset"] + ":" + str(len(pics))),
                data=data,
                mime=meta["mime"],
                type=int(op.get("type", 3)),
                description=op.get("description", ""),
                width=meta["width"],
                height=meta["height"],
            )
            if not 0 <= pic["type"] <= 20:
                raise ValueError("Invalid artwork type")
        if kind == "add":
            pics.append(pic)
            continue
        if kind == "replace_type":
            where = [i for i, p in enumerate(pics) if p["type"] == pic["type"]]
            pos = where[0] if where else len(pics)
            pics = [p for p in pics if p["type"] != pic["type"]]
            pics.insert(pos, pic)
            continue
        index = next(
            (i for i, p in enumerate(pics) if p.get("id") == op.get("id")), None
        )
        if index is None:
            raise ValueError(
                "Artwork changed or individual image is absent. Reload the gallery."
            )
        if kind == "remove":
            pics.pop(index)
        elif kind == "replace":
            if "type" not in op:
                pic["type"] = pics[index]["type"]
            pic["description"] = pic["description"] or pics[index].get(
                "description", ""
            )
            pics[index] = pic
        elif kind == "move":
            pics.insert(max(0, min(len(pics) - 1, int(op["to"]))), pics.pop(index))
        elif kind == "type":
            if not 0 <= int(op["type"]) <= 20:
                raise ValueError("Invalid artwork type")
            pics[index]["type"] = int(op["type"])
        else:
            raise ValueError("Invalid artwork operation")
    return pics


def edit(path, request):
    import mutagen
    from mutagen.id3 import ID3, APIC
    from mutagen.mp4 import MP4Tags, MP4Cover
    from mutagen.flac import Picture

    raw = mutagen.File(path)
    if raw.tags is None:
        raw.add_tags()
    pics = resolve(pictures(path), request)
    if isinstance(raw.tags, ID3):
        raw.tags.delall("APIC")
        used = set()
        for i, p in enumerate(pics):
            desc = p.get("description", "")
            while desc in used:
                desc += " [" + str(i) + "]"
            used.add(desc)
            raw.tags.add(
                APIC(
                    encoding=3,
                    mime=p["mime"],
                    type=p["type"],
                    desc=desc,
                    data=p["data"],
                )
            )
    elif isinstance(raw.tags, MP4Tags):
        if any(pic["type"] != 3 for pic in pics):
            raise ValueError(
                "M4A cannot store picture type labels; choose Front cover or edit individual cover images"
            )
        if any(p["mime"] not in ("image/jpeg", "image/png") for p in pics):
            raise ValueError(
                "M4A embeds JPEG/PNG only; convert the preview before staging"
            )
        raw.tags["covr"] = [
            MP4Cover(p["data"], imageformat=14 if p["mime"] == "image/png" else 13)
            for p in pics
        ]
    else:
        objects = []
        for p in pics:
            pic = Picture()
            pic.data = p["data"]
            pic.mime = p["mime"]
            pic.type = p["type"]
            pic.desc = p.get("description", "")
            for key in ("width", "height", "depth", "colors"):
                setattr(pic, key, p.get(key, 0))
            objects.append(pic)
        if hasattr(raw, "clear_pictures"):
            raw.clear_pictures()
            for pic in objects:
                raw.add_picture(pic)
        else:
            raw.tags["metadata_block_picture"] = [
                base64.b64encode(p.write()).decode() for p in objects
            ]
    raw.save()


def normalise(request):
    if "operations" in request:
        return dict(request)
    ops = []
    if request.get("replace") or request.get("remove"):
        ops.append(dict(op="clear"))
    if not request.get("remove"):
        preview = prepare(request)
        ops.append(
            dict(op="add", asset=preview["asset"], type=int(request.get("type", 3)))
        )
    return dict(operations=ops, folder=request.get("folder", ""))
