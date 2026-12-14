"""Reviewed scene exports and original-frame manifests. Sources are never changed."""

import json
from pathlib import Path
import re
import shutil
import uuid

import scenepack as scene
import video_common as media


def selected(doc, options):
    rows = [c for c in scene.clips(doc) if c["selected"]]
    if not rows:
        raise ValueError("Select clips explicitly before export")
    mode = options.get("mode", "accurate")
    if mode not in ("accurate", "copy"):
        raise ValueError("Choose accurate or stream-copy mode")
    result = []
    with scene.frames(doc["id"]) as c:
        for row in rows:
            item = dict(row)
            if mode == "copy":
                start = c.execute(
                    "SELECT n,t FROM frames WHERE k=1 AND n<=? ORDER BY n DESC LIMIT 1",
                    (row["startFrame"],),
                ).fetchone()
                end = c.execute(
                    "SELECT n,t FROM frames WHERE k=1 AND n>=? ORDER BY n LIMIT 1",
                    (row["endFrame"],),
                ).fetchone()
                item.update(
                    actualStart=start["t"] if start else 0,
                    actualEnd=end["t"] if end else doc["meta"]["timelineDuration"],
                    actualStartFrame=start["n"] if start else 0,
                    actualEndFrame=end["n"] if end else doc["meta"]["frameCount"],
                )
            else:
                item.update(
                    actualStart=row["start"],
                    actualEnd=row["end"],
                    actualStartFrame=row["startFrame"],
                    actualEndFrame=row["endFrame"],
                )
            item["warning"] = (
                "Stream copy snaps outward to keyframes; clips may overlap and include unselected frames. Container/audio packet boundaries can differ."
                if mode == "copy"
                else "Frame-accurate video; audio is clipped/re-encoded at the same source interval."
            )
            result.append(item)
    return result


def destinations(doc, row, options):
    if not options.get("characters"):
        return [""]
    chars = {
        c["id"]: media.safe_name(c.get("name") or "Unnamed " + c["id"][:6])
        for c in doc["state"]["characters"]
    }
    order = ([row["primary"]] if row.get("primary") else []) + [
        k for k in row["characters"] if k != row.get("primary")
    ]
    names = [chars[k] for k in order if k in chars]
    policy = options.get("shared", "shared")
    if policy not in ("shared", "every", "primary"):
        raise ValueError("Unknown shared-scene policy")
    if not names:
        return ["Unidentified"]
    if len(names) == 1 or policy == "primary":
        return [names[0]]
    return names if policy == "every" else ["Multiple Characters"]


def filename(doc, row, index, options):
    template = options.get("template", "{number:04d} - {startFrame}-{endFrame}")
    import string

    for _, field, spec, conversion in string.Formatter().parse(template):
        if field is not None and (
            field not in ("number", "startFrame", "endFrame", "title")
            or conversion
            or (spec and not re.fullmatch(r"0?[1-6]d", spec))
        ):
            raise ValueError(
                "Use simple title/frame/number fields with optional numeric padding up to six digits"
            )
    try:
        value = template.format(
            number=index,
            startFrame=row["startFrame"],
            endFrame=row["endFrame"],
            title=doc["name"],
        )
    except (KeyError, ValueError, IndexError, AttributeError):
        raise ValueError(
            "Use number, startFrame, endFrame and title filename fields"
        ) from None
    return media.safe_name(value) + ".mkv"


def review(d):
    doc = scene.load(d["id"])
    media.unchanged(doc["meta"])
    if doc["revision"] != int(d["revision"]):
        raise ValueError("Project changed; refresh export review")
    options = d.get("options", {})
    rows = selected(doc, options)
    used = set()
    for i, row in enumerate(rows, int(options.get("number", 1))):
        if not 0 <= i < 10000000:
            raise ValueError("Invalid numbering")
        row["files"] = [
            str(Path(folder) / filename(doc, row, i, options))
            for folder in destinations(doc, row, options)
        ]
        for path in row["files"]:
            if path.casefold() in used:
                raise ValueError("Export filename/character-folder collision")
            used.add(path.casefold())
    if options.get("mode") == "copy" and (
        options.get("crop") or options.get("encoder") == "resolve"
    ):
        raise ValueError(
            "Cropping and Resolve intermediate output require accurate re-encoding"
        )
    return dict(
        revision=doc["revision"],
        clips=rows,
        options=options,
        source=doc["meta"]["path"],
        name=doc["name"],
    )


def timeline_files(doc, rows, folder):
    # CMX3600 timecode cannot encode arbitrary VFR PTS; emit only when nominal CFR is verified.
    from fractions import Fraction

    fps = Fraction(doc["meta"]["video"].get("avg_frame_rate", "0/1"))
    rate = round(float(fps))
    with scene.frames(doc["id"]) as c:
        variable = (
            c.execute("SELECT max(d)-min(d) FROM frames WHERE d>0").fetchone()[0] or 0
        )
    if rate <= 0 or abs(float(fps) - rate) > 0.0001 or variable > 0.0001:
        return "EDL/FCPXML omitted: this source is VFR or uses a fractional rate; original PTS/frame ranges remain in scenes.json."

    def tc(n):
        h, n = divmod(n, rate * 3600)
        m, n = divmod(n, rate * 60)
        s, f = divmod(n, rate)
        return f"{h:02}:{m:02}:{s:02}:{f:02}"

    record = 0
    edl = ["TITLE: " + doc["name"], "FCM: NON-DROP FRAME"]
    import xml.etree.ElementTree as X

    root = X.Element("fcpxml", version="1.10")
    resources = X.SubElement(root, "resources")
    fmt = X.SubElement(
        resources,
        "format",
        id="r1",
        frameDuration=f"1/{rate}s",
        width=str(doc["meta"]["video"]["width"]),
        height=str(doc["meta"]["video"]["height"]),
    )
    asset = X.SubElement(
        resources,
        "asset",
        id="r2",
        name=doc["name"],
        start="0s",
        duration=f"{doc['meta']['frameCount']}/{rate}s",
        hasVideo="1",
        format="r1",
    )
    X.SubElement(
        asset,
        "media-rep",
        kind="original-media",
        src=Path(doc["meta"]["path"]).as_uri(),
    )
    lib = X.SubElement(root, "library")
    event = X.SubElement(lib, "event", name=doc["name"])
    project = X.SubElement(event, "project", name=doc["name"])
    sequence = X.SubElement(
        project,
        "sequence",
        format="r1",
        duration=f"{sum(r['endFrame'] - r['startFrame'] for r in rows)}/{rate}s",
        tcStart="0s",
        tcFormat="NDF",
    )
    spine = X.SubElement(sequence, "spine")
    for i, row in enumerate(rows, 1):
        length = row["endFrame"] - row["startFrame"]
        edl.append(
            f"{i:03}  AX       V     C        {tc(row['startFrame'])} {tc(row['endFrame'])} {tc(record)} {tc(record + length)}"
        )
        edl.append("* FROM CLIP NAME: " + Path(doc["meta"]["path"]).name)
        X.SubElement(
            spine,
            "asset-clip",
            name=f"Scene {i}",
            ref="r2",
            offset=f"{record}/{rate}s",
            start=f"{row['startFrame']}/{rate}s",
            duration=f"{length}/{rate}s",
        )
        record += length
    (folder / "timeline.edl").write_text("\n".join(edl) + "\n")
    X.ElementTree(root).write(
        folder / "timeline.fcpxml", encoding="utf-8", xml_declaration=True
    )
    return "Experimental integer-CFR EDL/FCPXML generated; validate relinking, timecode and audio in Resolve before relying on it."


def export(d, work, report):
    reviewed = review(d)
    doc = scene.load(d["id"])
    options = reviewed["options"]
    folder = work / media.safe_name(doc["name"])
    folder.mkdir()
    crop = None
    if options.get("crop"):
        # Reuse Framecut's validated analysis, without its export wrapper.
        from server import apps

        analysis = apps["crop"].process(
            dict(action="analyse", path=doc["meta"]["path"])
        )
        crop = analysis.get("crop")
        if not crop:
            raise ValueError(
                "Framecut did not find a validated crop; review source in Framecut"
            )
    encoded = []
    for i, row in enumerate(reviewed["clips"]):
        output = folder / row["files"][0]
        output.parent.mkdir(parents=True, exist_ok=True)
        source_seek = (
            row["actualStart"]
            + doc["meta"]["firstPTS"]
            - float(doc["meta"]["format"].get("start_time", 0))
        )
        length = row["actualEnd"] - row["actualStart"]
        args = [
            "-ss",
            f"{source_seek:.9f}",
            "-i",
            doc["meta"]["path"],
            "-t",
            f"{length:.9f}",
            "-map",
            "0:v:0",
        ]
        audio = options.get("audio", "all")
        if audio != "none":
            if audio == "all":
                args += ["-map", "0:a?"]
            else:
                if not re.fullmatch(r"\d+", str(audio)):
                    raise ValueError("Invalid audio track")
                args += ["-map", f"0:a:{int(audio)}"]
        if options.get("mode", "accurate") == "copy":
            args += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        else:
            if options.get("encoder") == "resolve":
                args += [
                    "-c:v",
                    "dnxhd",
                    "-profile:v",
                    "dnxhr_hq",
                    "-pix_fmt",
                    "yuv422p",
                    "-c:a",
                    "pcm_s16le",
                ]
            else:
                args += [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                ]
            if crop:
                args += ["-vf", "crop=" + crop]
            args += ["-fps_mode", "vfr"]
        media.run(media.ffmpeg([*args, output]))
        media.decode(output)
        for name in row["files"][1:]:
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os_link = __import__("os").link(output, target)
            except OSError:
                shutil.copy2(output, target)
        row["originalPTSStart"] = row["start"] + doc["meta"]["firstPTS"]
        row["originalPTSEnd"] = row["end"] + doc["meta"]["firstPTS"]
        row["outputMetadata"] = media.probe(output)["streams"]
        encoded.append(output)
        report((i + 1) / len(reviewed["clips"]) * 90)
    if options.get("combine"):
        concat = work / "concat.txt"
        # Paths are generated locally, safely quoted for the concat demuxer.
        concat.write_text(
            "".join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in encoded)
        )
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    concat,
                    "-c",
                    "copy",
                    folder / "combined.mkv",
                ]
            )
        )
        media.decode(folder / "combined.mkv")
    reviewed["sourceStamp"] = doc["meta"]["stamp"]
    reviewed["sourceTimecode"] = doc["meta"]["video"].get("tags", {}).get(
        "timecode"
    ) or doc["meta"]["format"].get("tags", {}).get("timecode")
    reviewed["timelineNote"] = (
        timeline_files(doc, reviewed["clips"], folder)
        if options.get("timeline")
        else "Timeline export not requested."
    )
    (folder / "scenes.json").write_text(
        json.dumps(reviewed, indent=2, ensure_ascii=False)
    )
    media.unchanged(doc["meta"])
    report(100)
    return dict(
        output=str(folder),
        message=f"Exported {len(encoded)} selected scenes with original PTS/frame manifest. {reviewed['timelineNote']}",
    )
