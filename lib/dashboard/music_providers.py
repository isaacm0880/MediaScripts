"""Opt-in provider requests with persistent caching and conservative pacing."""

import hashlib, json, os, time, threading, uuid
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import subprocess as sp
import music

lock = threading.Lock()
last = 0


def request(base, params=None):
    global last
    url = base + ("?" + urlencode(params) if params else "")
    key = hashlib.sha256(url.encode()).hexdigest()
    cache = music.home() / "cache"
    cache.mkdir(exist_ok=True)
    path = cache / key
    with lock:
        if path.exists() and time.time() - path.stat().st_mtime < 86400 * 7:
            return json.loads(path.read_text())
        time.sleep(max(0, 1.1 - (time.monotonic() - last)))
        try:
            with urlopen(
                Request(
                    url,
                    headers={
                        "User-Agent": "MediaScripts/0.4 (https://github.com/isaacm0880/MediaScripts)",
                        "Accept": "application/json",
                    },
                ),
                timeout=25,
            ) as r:
                data = json.load(r)
            path.write_text(json.dumps(data))
            return data
        except Exception:
            raise ValueError(
                "Metadata provider unavailable. Try later or edit manually."
            ) from None
        finally:
            last = time.monotonic()


def api(d):
    action = d["action"]
    if action == "search":
        kind = d.get("kind", "release")
        if kind not in ("release", "recording"):
            raise ValueError("Invalid search type")
        return request(
            "https://musicbrainz.org/ws/2/" + kind,
            dict(query=d["query"], fmt="json", limit=20),
        )
    if action in ("release", "artwork"):
        mbid = str(uuid.UUID(d["id"]))
        return request(
            (
                "https://coverartarchive.org/release/"
                if action == "artwork"
                else "https://musicbrainz.org/ws/2/release/"
            )
            + mbid,
            None
            if action == "artwork"
            else dict(
                fmt="json", inc="recordings+artist-credits+labels+release-groups"
            ),
        )
    if action == "lyrics":
        return request("https://lrclib.net/api/search", dict(q=d["query"]))
    if action == "fingerprint":
        p = music.track(d["path"])["path"]
        try:
            raw = json.loads(sp.check_output(["fpcalc", "-json", p], stderr=sp.DEVNULL))
        except Exception:
            raise ValueError("Install chromaprint to provide fpcalc.") from None
        client = os.getenv("MEDIA_ACOUSTID_CLIENT")
        user = os.getenv("MEDIA_ACOUSTID_USER")
        if not client:
            raise ValueError("Set MEDIA_ACOUSTID_CLIENT on the server.")
        params = dict(
            client=client,
            duration=raw["duration"],
            fingerprint=raw["fingerprint"],
            meta="recordings releases",
        )
        if user:
            params["user"] = user
        return request("https://api.acoustid.org/v2/lookup", params)
    raise ValueError("Unknown provider action")


def download_art(url):
    from urllib.parse import urlparse
    import base64

    host = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or not (
        host == "coverartarchive.org"
        or host.endswith(".archive.org")
        or host == "archive.org"
    ):
        raise ValueError("Choose a Cover Art Archive image URL")
    try:
        with urlopen(
            Request(
                url,
                headers={
                    "User-Agent": "MediaScripts/0.4 (https://github.com/isaacm0880/MediaScripts)"
                },
            ),
            timeout=30,
        ) as r:
            data = r.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise ValueError("Artwork exceeds 20 MiB")
        return dict(data=base64.b64encode(data).decode())
    except Exception:
        raise ValueError("Artwork download failed") from None
