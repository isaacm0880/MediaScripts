"""Read-only local capability checks."""

from pathlib import Path
import os
import shutil
import subprocess
import sys


def model():
    root = Path(os.getenv("U2NET_HOME") or Path.home() / ".u2net")
    return next(
        (p for p in (root / "u2net.onnx", root / "models/u2net/u2net.onnx") if p.is_file()), None
    )


def ai_python():
    local = Path.home() / ".local/share/media-tools/ai/bin/python"
    scenes = Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/scenes/bin/python'
    return os.getenv("MEDIA_AI_PYTHON") or (str(local) if local.is_file() else str(scenes) if scenes.is_file() else sys.executable)


def command_paths(names):
    """Shared cheap executable diagnostics; never execute a tool or install it."""
    return {name: shutil.which(name) or 'Missing' for name in names}


def dependency_status(dependency):
    import importlib.util
    kind, name = dependency['kind'], dependency['name']
    if kind == 'command':
        detail = command_paths([name])[name]
        return dict(available=detail != 'Missing', detail=detail)
    if kind == 'python':
        try:
            available = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            available = False
        return dict(available=available, detail='Available' if available else 'Missing Python package')
    path = model()
    return dict(available=bool(path), detail=str(path) if path else 'No local model; explicit installation required')


def inspect():
    import importlib.util
    names = "ffmpeg ffprobe magick kdialog gimp dwebp avifdec vainfo qdbus6".split()
    info = command_paths(names)
    info['Music tagging'] = 'Mutagen available' if importlib.util.find_spec('mutagen') else 'Install python-mutagen'
    import scene_models
    info['Scene optional Python']=scene_models.python()
    info['Scene local models']=', '.join(p.stem for p in scene_models.home().glob('*.onnx')) or 'None; explicit downloads only'
    info['Chromaprint'] = shutil.which('fpcalc') or 'Optional fpcalc missing'
    info["Home storage"] = f"{shutil.disk_usage(Path.home()).free / 2**30:.1f} GiB free"
    info["U²-Net"] = str(model() or "No local model")
    try:
        check = subprocess.run(
            [ai_python(), "-c", "import onnxruntime, PIL, numpy"], capture_output=True, timeout=10
        )
        info["AI runtime"] = "Missing packages" if check.returncode else ai_python()
    except (OSError, subprocess.TimeoutExpired) as exc:
        info["AI runtime"] = str(exc)
    if shutil.which("ffmpeg"):
        info["Studio speed and pitch"] = "Rubber Band available" if "rubberband" in subprocess.run(["ffmpeg","-hide_banner","-filters"],capture_output=True,text=True).stdout else "Requires FFmpeg with rubberband"
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True
        )
        info["Encoders"] = ", ".join(
            line.split()[1]
            for line in result.stdout.splitlines()
            if line.startswith((" V", " A")) and "=" not in line
        )
    info["VA-API"] = "No render device detected. Use CPU presets."
    for node in Path("/dev/dri").glob("renderD*"):
        info["VA-API"] = "Select a CPU preset if the requested encode profile is unavailable."
        driver = (Path("/sys/class/drm") / node.name / "device/driver").resolve().name
        info[str(node)] = driver
        if shutil.which("vainfo"):
            try:
                result = subprocess.run(
                    ["vainfo", "--display", "drm", "--device", str(node)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                info[str(node)] += " · " + (
                    result.stderr[-300:]
                    if result.returncode
                    else ", ".join(
                        line.strip()
                        for line in result.stdout.splitlines()
                        if "EncSlice" in line or "Driver version" in line
                    )
                )
            except subprocess.TimeoutExpired:
                info[str(node)] += " · Probe timed out"
    return info
