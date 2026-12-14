"""Local scene proposals. Detection never accepts a boundary or exports footage."""

import json
import re
import subprocess as sp

import video_common as media


def detect(doc, options, work, report):
    import scenepack

    threshold = options["threshold"]
    minimum = options["minimum"]
    if not 0.1 <= threshold <= 100 or not 0.04 <= minimum <= 3600:
        raise ValueError("Invalid sensitivity/minimum duration")
    source = doc["meta"]["path"]
    found = []
    if options["engine"] == "pyscenedetect":
        try:
            from scenedetect import detect as scenes
            from scenedetect.detectors import ContentDetector, ThresholdDetector
        except ImportError:
            raise ValueError(
                "Optional PySceneDetect is not installed in this Python environment"
            ) from None
        for detector, kind in [
            (ContentDetector(threshold=threshold, min_scene_len=minimum), "hard cut"),
            (ThresholdDetector(threshold=12, min_scene_len=minimum), "fade"),
        ]:
            for start, end in scenes(source, detector):
                if start.get_seconds() > 0:
                    found.append((start.get_seconds(), kind))
    elif options["engine"] == "ffmpeg":
        log = work / "scenes.log"
        with log.open("wb") as output:
            result = sp.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-hide_banner",
                    "-i",
                    source,
                    "-map",
                    "0:v:0",
                    "-vf",
                    f"scale=320:-2,scdet=threshold={threshold},blackdetect=d=0.08:pix_th=0.10",
                    "-an",
                    "-f",
                    "null",
                    "-",
                ],
                stdout=sp.DEVNULL,
                stderr=output,
            )
        if result.returncode:
            raise ValueError(
                "FFmpeg scene analysis failed; inspect source decode diagnostics"
            )
        with log.open(errors="replace") as lines:
            for line in lines:
                hard = re.search(r"lavfi.scd.time: ([\d.]+)", line)
                fade = re.search(r"black_start:([\d.]+) black_end:([\d.]+)", line)
                if hard:
                    found.append((float(hard[1]) - doc["meta"]["firstPTS"], "hard cut"))
                if fade:
                    found.append(
                        (
                            (float(fade[1]) + float(fade[2])) / 2
                            - doc["meta"]["firstPTS"],
                            "fade through black",
                        )
                    )
    else:
        raise ValueError(
            "Unknown detector; TransNetV2 is evaluated separately, not silently substituted"
        )
    result = []
    duration = doc["meta"]["timelineDuration"]
    for seconds, kind in sorted(found):
        frame = scenepack.nearest(doc, seconds + 0.00001)
        actual = scenepack.at(doc, frame)
        if actual < minimum or duration - actual < minimum:
            continue
        if result and actual - scenepack.at(doc, result[-1]["frame"]) < minimum:
            continue
        result.append(dict(frame=frame, kind=kind, engine=options["engine"]))
    report(100)
    return result
