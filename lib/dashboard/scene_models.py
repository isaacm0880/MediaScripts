"""Pinned opt-in local model assets. Download verifies both size and SHA-256."""

import os
from pathlib import Path
import subprocess as sp
import sys
import uuid
from urllib.request import urlopen

import video_common as media

ZOO = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
CATALOG = {
    "yunet": dict(
        name="YuNet 2023mar face detector",
        bytes=232589,
        sha256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        url=f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{ZOO}/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        license="MIT",
        mode="live",
    ),
    "sface": dict(
        name="SFace 2021dec face embedding",
        bytes=38696353,
        sha256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        url=f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{ZOO}/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        license="Apache-2.0",
        mode="live",
    ),
    "anime-face": dict(
        name="Anime face v1.4 small",
        bytes=44583229,
        sha256="403b5bc93b6ff789b7d183418df4a1364049bac00c24acd927604a7ff6891483",
        url="https://huggingface.co/deepghs/anime_face_detection/resolve/784dc4c0bb692351ddcdbe6131a050b17d3025d5/face_detect_v1.4_s/model.onnx",
        license="Model card: MIT; inspect upstream terms",
        mode="anime",
    ),
    "ccip": dict(
        name="CCIP caformer-5 FP32 anime embedding",
        bytes=150248245,
        sha256="885f91acf5e77907c023b798d9250dfd11cf9b8960a5bd5af338d7160a9309ea",
        url="https://huggingface.co/deepghs/ccip_onnx/resolve/eb2acdd29af1703388d3d0c04221add322bc9110/ccip-caformer-5_fp32/model_feat.onnx",
        license="OpenRAIL; inspect model licence restrictions",
        mode="anime",
    ),
    "ccip-metric": dict(
        name="CCIP learned pair distance",
        bytes=1618,
        sha256="b1d3bda200fade097f58fa28ad4b1af5fa8f92e086160c6e6849197e28c82b77",
        url="https://huggingface.co/deepghs/ccip_onnx/resolve/eb2acdd29af1703388d3d0c04221add322bc9110/ccip-caformer-5_fp32/model_metrics.onnx",
        license="OpenRAIL",
        mode="anime",
    ),
}


def home():
    import scenepack

    root = Path(os.getenv("MEDIA_SCENE_MODEL_HOME") or scenepack.home() / "models")
    root.mkdir(parents=True, exist_ok=True)
    return root


def python():
    local = (
        Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
        / "media-tools/scenes/bin/python"
    )
    return os.getenv("MEDIA_SCENE_PYTHON") or (
        str(local) if local.is_file() else sys.executable
    )


def catalog():
    try:
        result = sp.run(
            [python(), "-c", "import cv2, onnxruntime, PIL; print(cv2.__version__)"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        runtime = (
            result.stdout.strip()
            if result.returncode == 0
            else "Missing optional cv2/onnxruntime/Pillow runtime"
        )
    except (OSError, sp.TimeoutExpired):
        runtime = "Optional runtime unavailable"
    return dict(
        python=python(),
        runtime=runtime,
        models=[
            dict(key=k, **v, installed=(home() / (k + ".onnx")).is_file())
            for k, v in CATALOG.items()
        ],
        disclosure="Analysis is local. Only explicitly confirmed model downloads use the network. Similarity is fallible; review clusters and unknown scenes.",
    )


def download(keys, confirm, report=lambda p: None):
    if confirm is not True:
        raise ValueError(
            "Review model sizes/licences and explicitly confirm downloading"
        )
    if not keys or set(keys) - set(CATALOG):
        raise ValueError("Unknown model selection")
    root = home()
    required = sum(CATALOG[k]["bytes"] for k in keys)
    import shutil

    if shutil.disk_usage(root).free < required + 1024 * 1024:
        raise ValueError("Insufficient model storage")
    for index, key in enumerate(keys):
        spec = CATALOG[key]
        target = root / (key + ".onnx")
        if (
            target.is_file()
            and target.stat().st_size == spec["bytes"]
            and media.digest(target) == spec["sha256"]
        ):
            continue
        part = root / (uuid.uuid4().hex + ".part")
        try:
            total = 0
            with urlopen(spec["url"], timeout=45) as response, part.open("xb") as out:
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > spec["bytes"]:
                        raise ValueError("Unexpected model size; no file installed")
                    out.write(chunk)
                    report(100 * (index + total / spec["bytes"]) / len(keys))
                out.flush()
                os.fsync(out.fileno())
            if total != spec["bytes"] or media.digest(part) != spec["sha256"]:
                raise ValueError("Model checksum verification failed")
            if target.exists():
                raise ValueError(
                    "A different model already occupies this name; inspect/remove it explicitly"
                )
            os.link(part, target)
        finally:
            part.unlink(missing_ok=True)
    return dict(
        output="",
        message="Selected local model files downloaded and verified. No analysis started.",
    )


def require(mode):
    if mode not in ("live", "anime"):
        raise ValueError("Choose live-action or anime analysis")
    result = {}
    for key, spec in CATALOG.items():
        if spec["mode"] != mode:
            continue
        path = home() / (key + ".onnx")
        import ai_models
        central = ai_models.location(key) / (key + ".onnx")
        if central.is_file():path=central
        if (
            not path.is_file()
            or path.stat().st_size != spec["bytes"]
            or media.digest(path) != spec["sha256"]
        ):
            raise ValueError(
                "Model missing or changed: "
                + spec["name"]
                + ". Use explicit model setup."
            )
        result[key] = str(path)
    return result
