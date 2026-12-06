#!/usr/bin/env python3
"""Publish DaVinci Resolve Studio activity to the local Discord client on Linux."""

import argparse
import logging
import os
import json
from pathlib import Path
import re
import signal
import socket
import struct
import sys
import time
import uuid

DEFAULT_APP_ID = "1569716153356525648"

PAGES = {
    "media": "Managing media",
    "photo": "Editing photos",
    "cut": "Cutting footage",
    "edit": "Editing",
    "fusion": "Compositing in Fusion",
    "color": "Colour grading",
    "fairlight": "Mixing audio",
    "deliver": "On the Deliver page",
}


def load_resolve_api(root):
    api = Path(os.environ.get("RESOLVE_SCRIPT_API", root / "Developer/Scripting"))
    library = root / "libs/Fusion/fusionscript.so"
    if not library.is_file():
        library = root / "libs/fusionscript.so"
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", str(library))
    sys.path.insert(0, str(api / "Modules"))
    import DaVinciResolveScript

    return DaVinciResolveScript


def resolve_process(executable):
    """Return a PID and start time so a fast restart starts a new timer."""
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if (entry / "exe").resolve(strict=True) == executable:
                start_time = (entry / "stat").read_text().rsplit(")", 1)[1].split()[19]
                return int(entry.name), start_time
        except (OSError, ValueError, IndexError):
            continue
    return None


def resolve_status(api, args):
    resolve = api.scriptapp("Resolve")
    if not resolve:
        return None
    manager = resolve.GetProjectManager()
    if not manager:
        return None
    project = manager.GetCurrentProject()
    if not project:
        return {"details": "In Project Manager"}
    page = resolve.GetCurrentPage()
    rendering = getattr(project, "IsRenderingInProgress", None)
    details = "Rendering" if callable(rendering) and rendering() else PAGES.get(page, "Working in Resolve")
    activity = {"details": details}
    if not args.hide_project_name:
        name = project.GetName()
        if name:
            state = f"Project: {name}"
            activity["state"] = state if len(state) <= 128 else state[:127] + "…"
    if args.image_key:
        activity["assets"] = {"large_image": args.image_key, "large_text": "DaVinci Resolve"}
    return activity


class DiscordIPC:
    def __init__(self, app_id):
        self.app_id = app_id
        self.connection = None

    def connect(self):
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        directories = [runtime, os.path.join(runtime, "app/com.discordapp.Discord")]
        directories.extend(os.environ.get(key) for key in ("TMPDIR", "TMP", "TEMP"))
        directories.append("/tmp")
        for directory in dict.fromkeys(filter(None, directories)):
            for index in range(10):
                connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                connection.settimeout(2)
                try:
                    connection.connect(os.path.join(directory, f"discord-ipc-{index}"))
                except OSError:
                    connection.close()
                    continue
                self.connection = connection
                try:
                    self.send(0, {"v": 1, "client_id": self.app_id})
                    self.wait_for(lambda frame: frame.get("evt") == "READY")
                except (OSError, ValueError):
                    self.close()
                    raise
                return
        raise ConnectionError("Discord IPC socket unavailable. Open the Discord desktop app.")

    def send(self, opcode, payload):
        data = json.dumps(payload).encode("utf-8")
        self.connection.sendall(struct.pack("<II", opcode, len(data)) + data)

    def read_exactly(self, size, deadline):
        data = bytearray()
        while len(data) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Discord IPC response timed out")
            self.connection.settimeout(remaining)
            chunk = self.connection.recv(size - len(data))
            if not chunk:
                raise ConnectionError("Discord IPC disconnected")
            data.extend(chunk)
        return data

    def wait_for(self, matches):
        deadline = time.monotonic() + 2
        while True:
            opcode, size = struct.unpack("<II", self.read_exactly(8, deadline))
            if size > 1024 * 1024:
                raise ValueError("Discord IPC frame exceeds the expected size")
            frame = json.loads(self.read_exactly(size, deadline))
            if opcode == 3:
                self.send(4, frame)
            elif opcode == 2 or frame.get("evt") == "ERROR":
                raise ConnectionError(frame.get("message") or str(frame.get("data") or frame))
            elif opcode == 1 and matches(frame):
                return

    def set_activity(self, activity):
        nonce = str(uuid.uuid4())
        self.send(1, {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": os.getpid(), "activity": activity},
            "nonce": nonce,
        })
        self.wait_for(lambda frame: frame.get("nonce") == nonce)

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None


def run(api, executable, args, stop):
    discord = DiscordIPC(args.app_id)
    last_process = None
    last_error = None
    published = None
    refresh_at = 0
    started = 0
    try:
        while not stop():
            process = resolve_process(executable)
            if process != last_process:
                started = int(time.time())
                last_process = process

            activity = None
            error = None
            if process is not None:
                try:
                    activity = resolve_status(api, args)
                    if activity is None:
                        error = "Waiting for the Resolve API. Check External scripting is set to Local."
                    else:
                        activity["timestamps"] = {"start": started}
                except Exception as exc:
                    error = f"Resolve API unavailable: {exc}"

            try:
                if activity is not None and discord.connection is None:
                    discord.connect()
                if discord.connection is not None and (
                    activity != published or time.monotonic() >= refresh_at
                ):
                    discord.set_activity(activity)
                    published = activity
                    refresh_at = time.monotonic() + 15
                if activity is None:
                    discord.close()
            except (OSError, ValueError) as exc:
                error = f"Discord: {exc}"
                discord.close()
                published = None

            if error and error != last_error:
                logging.warning("%s", error)
            if not error and last_error:
                logging.info("Connection recovered or Resolve closed.")
            last_error = error

            for _ in range(20):
                if stop():
                    break
                time.sleep(0.1)
    finally:
        if discord.connection is not None:
            try:
                discord.set_activity(None)
            except (OSError, ValueError):
                pass
            finally:
                discord.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app-id",
        default=os.environ.get("DISCORD_APPLICATION_ID") or DEFAULT_APP_ID,
        help="Override the bundled Discord application ID",
    )
    parser.add_argument("--resolve-root", type=Path, default=Path("/opt/resolve"))
    parser.add_argument("--hide-project-name", action="store_true")
    parser.add_argument("--image-key", help="Optional Discord Rich Presence asset key")
    args = parser.parse_args()
    if not args.app_id or not re.fullmatch(r"[0-9]+", args.app_id):
        parser.error("provide a numeric Discord application ID with --app-id")

    root = args.resolve_root.expanduser().resolve()
    executable = (root / "bin/resolve").resolve()
    if not executable.is_file():
        parser.error(f"Resolve executable missing at {executable}. Check --resolve-root.")
    try:
        api = load_resolve_api(root)
    except (ImportError, OSError) as exc:
        parser.error(f"could not load the Resolve scripting API: {exc}")

    stopping = False

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logging.info("Watching for DaVinci Resolve Studio. Press Ctrl+C to stop.")
    run(api, executable, args, lambda: stopping)


if __name__ == "__main__":
    main()
