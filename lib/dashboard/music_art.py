"""Embedded cover inspection and explicit edits using Mutagen."""

import base64
from pathlib import Path
import subprocess as sp
import tempfile


def pictures(path):
    import mutagen
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4Tags
    from mutagen.flac import Picture

    raw = mutagen.File(path)
    tags = raw.tags
    if isinstance(tags, ID3):
        return [
            dict(data=p.data, mime=p.mime, type=p.type) for p in tags.getall("APIC")
        ]
    if isinstance(tags, MP4Tags):
        return [
            dict(
                data=bytes(p),
                mime="image/png" if p.imageformat == 14 else "image/jpeg",
                type=3,
            )
            for p in tags.get("covr", [])
        ]
    pics = getattr(raw, "pictures", None)
    if pics is None:
        pics = [
            Picture(base64.b64decode(p))
            for p in (tags or {}).get("metadata_block_picture", [])
        ]
    return [dict(data=p.data, mime=p.mime, type=p.type) for p in pics]


def view(path, thumbnail=False):
    out = []
    for pic in pictures(path):
        with tempfile.NamedTemporaryFile() as f:
            f.write(pic["data"])
            f.flush()
            p = sp.run(
                ["magick", "identify", "-format", "%wx%h", f.name],
                capture_output=True,
                text=True,
            )
        if thumbnail:
            with tempfile.NamedTemporaryFile() as f:
                f.write(pic["data"])
                f.flush()
                preview = sp.run(
                    ["magick", f.name + "[0]", "-thumbnail", "250x250>", "png:-"],
                    capture_output=True,
                    check=True,
                ).stdout
            pic = dict(pic, data=preview, mime="image/png")
        out.append(
            dict(
                type=pic["type"],
                mime=pic["mime"],
                bytes=len(pic["data"]),
                dimensions=p.stdout,
                src="data:"
                + pic["mime"]
                + ";base64,"
                + base64.b64encode(pic["data"]).decode(),
            )
        )
    return out


def edit(path, request):
    import mutagen
    from mutagen.id3 import ID3, APIC
    from mutagen.mp4 import MP4Tags, MP4Cover
    from mutagen.flac import Picture

    raw = mutagen.File(path)
    if raw.tags is None:
        raw.add_tags()
    pics = [] if request.get("replace") else pictures(path)
    if not request.get("remove"):
        data = base64.b64decode(request["data"], validate=True)
        if len(data) > 20 * 1024 * 1024:
            raise ValueError("Artwork limit is 20 MiB")
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "source"
            out = Path(t) / "cover.jpg"
            src.write_bytes(data)
            width = int(request.get("width") or 2000)
            quality = int(request.get("quality") or 90)
            if not 50 <= width <= 6000 or not 1 <= quality <= 100:
                raise ValueError("Invalid artwork dimensions or quality")
            sp.run(
                [
                    "magick",
                    str(src) + "[0]",
                    "-auto-orient",
                    "-thumbnail",
                    f"{width}x{width}>",
                    "-background",
                    "white",
                    "-alpha",
                    "remove",
                    "-quality",
                    str(quality),
                    out,
                ],
                capture_output=True,
                check=True,
            )
            data = out.read_bytes()
        pics.append(
            dict(data=data, mime="image/jpeg", type=int(request.get("type", 3)))
        )
    if isinstance(raw.tags, ID3):
        raw.tags.delall("APIC")
        for i, p in enumerate(pics):
            raw.tags.add(
                APIC(
                    encoding=3,
                    mime=p["mime"],
                    type=p["type"],
                    desc=str(i),
                    data=p["data"],
                )
            )
    elif isinstance(raw.tags, MP4Tags):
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
