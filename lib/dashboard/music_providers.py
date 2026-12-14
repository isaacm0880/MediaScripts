"""Opt-in provider requests with persistent caching and conservative pacing."""

import hashlib, json, os, time, threading, uuid
from contextlib import contextmanager
import fcntl
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import subprocess as sp
import music

lock = threading.Lock()
last = 0


@contextmanager
def provider_guard():
    with lock, (music.home() / "provider.lock").open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield handle


def finished(handle):
    handle.seek(0)
    handle.truncate()
    handle.write(str(time.time()))
    handle.flush()


def pace(handle):
    handle.seek(0)
    try:
        previous = float(handle.read() or 0)
    except ValueError:
        previous = 0
    time.sleep(max(0, min(1.1, 1.1 - (time.time() - previous))))
    finished(handle)


def request(base, params=None):
    global last
    url = base + ("?" + urlencode(params) if params else "")
    key = hashlib.sha256(url.encode()).hexdigest()
    cache = music.home() / "cache"
    cache.mkdir(exist_ok=True)
    path = cache / key
    with provider_guard() as guard:
        if path.exists() and time.time() - path.stat().st_mtime < 86400 * 7:
            return json.loads(path.read_text())
        pace(guard)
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
            finished(guard)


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
        params = (
            dict(q=d["query"])
            if d.get("query")
            else {
                k: d[k] for k in ("artist_name", "track_name", "album_name") if d.get(k)
            }
        )
        if not params.get("q") and not params.get("track_name"):
            raise ValueError("Enter a title for lyrics search")
        rows = request("https://lrclib.net/api/search", params)
        duration = float(d.get("duration") or 0)
        rows = [
            dict(
                row,
                durationDifference=abs(float(row.get("duration") or 0) - duration)
                if duration
                else None,
            )
            for row in rows
        ]
        return sorted(rows, key=lambda r: r["durationDifference"] or 0)
    if action == "commons_art":
        import html, re

        response = request(
            "https://commons.wikimedia.org/w/api.php",
            dict(
                action="query",
                format="json",
                generator="search",
                gsrsearch=d["query"],
                gsrnamespace=6,
                gsrlimit=10,
                prop="imageinfo",
                iiprop="url|size|mime|extmetadata",
                iiurlwidth=250,
            ),
        )
        images = []
        for page in response.get("query", {}).get("pages", {}).values():
            for image in page.get("imageinfo", []):
                if image.get("mime") not in (
                    "image/jpeg",
                    "image/png",
                    "image/webp",
                    "image/gif",
                ):
                    continue
                ext = image.get("extmetadata", {})
                clean = lambda name: html.unescape(
                    re.sub("<[^>]*>", "", ext.get(name, {}).get("value", ""))
                )
                images.append(
                    dict(
                        title=page["title"],
                        image=image["url"],
                        thumbnail=image.get("thumburl"),
                        width=image.get("width"),
                        height=image.get("height"),
                        bytes=image.get("size"),
                        mime=image.get("mime"),
                        source="Wikimedia Commons",
                        sourceUrl=image.get("descriptionurl"),
                        license=clean("LicenseShortName"),
                        attribution=clean("Artist"),
                        types=["Artist / other"],
                    )
                )
        return dict(images=images)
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


def public_url(url):
    import ipaddress, socket
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Choose a public HTTPS image URL without credentials")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            not ipaddress.ip_address(row[4][0]).is_global for row in addresses
        ):
            raise ValueError("Private and local image URLs are not supported")
    except OSError:
        raise ValueError("Artwork host unavailable") from None
    return url


def download_art(url, public=False):
    from urllib.parse import urlparse
    from urllib.request import HTTPRedirectHandler, build_opener
    import base64

    global last
    host = urlparse(url).hostname or ""
    if not public and not (
        host in ("coverartarchive.org", "archive.org", "upload.wikimedia.org")
        or host.endswith(".archive.org")
    ):
        raise ValueError("Choose a Cover Art Archive or Wikimedia image URL")
    public_url(url)

    class Redirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            public_url(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    cache = music.home() / "image-cache"
    cache.mkdir(exist_ok=True)
    path = cache / hashlib.sha256(url.encode()).hexdigest()
    with provider_guard() as guard:
        if path.exists() and time.time() - path.stat().st_mtime < 86400 * 7:
            data = path.read_bytes()
        else:
            pace(guard)
            try:
                with build_opener(Redirect()).open(
                    Request(
                        url,
                        headers={
                            "User-Agent": "MediaScripts/0.4 (https://github.com/isaacm0880/MediaScripts)"
                        },
                    ),
                    timeout=30,
                ) as response:
                    data = response.read(20 * 1024 * 1024 + 1)
                if len(data) > 20 * 1024 * 1024:
                    raise ValueError("Artwork exceeds 20 MiB")
                import music_art

                music_art.info(data)
                path.write_bytes(data)
            except Exception:
                raise ValueError(
                    "Artwork download failed; choose a direct raster image URL"
                ) from None
            finally:
                last = time.monotonic()
                finished(guard)
    return dict(data=base64.b64encode(data).decode(), source=url)
