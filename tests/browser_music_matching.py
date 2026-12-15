"""Intelligent alignment and explicit acceptance, using synthetic media/providers."""

from browser_helpers import choose_tool

import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright, expect


def credit(name):
    return [{"artist": {"name": name}, "name": name}]


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    library = Path(tmp) / "library"
    library.mkdir()
    for name, title, artist, disc, track, duration in [
        ("z-opening", "Opening", "Alice", 1, 1, 0.3),
        ("a-finale", "Finale", "Carol", 2, 1, 0.5),
        ("noise", "Unrelated noise", "Nobody", 9, 90, 0.7),
    ]:
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=d={duration}",
                "-metadata",
                f"title={title}",
                "-metadata",
                f"artist={artist}",
                "-metadata",
                f"discnumber={disc}",
                "-metadata",
                f"tracknumber={track}",
                library / (name + ".flac"),
            ],
            check=True,
        )
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in library.iterdir()}
    release = {
        "id": "11111111-1111-1111-1111-111111111111",
        "title": "Compilation (Deluxe)",
        "artist-credit": credit("Various Artists"),
        "media": [
            {
                "position": 1,
                "track-count": 1,
                "tracks": [
                    {
                        "position": 1,
                        "title": "Opening",
                        "length": 300,
                        "recording": {"id": "r1", "artist-credit": credit("Alice")},
                    }
                ],
            },
            {
                "position": 2,
                "track-count": 2,
                "tracks": [
                    {
                        "position": 1,
                        "title": "Finale",
                        "length": 500,
                        "recording": {"id": "r2", "artist-credit": credit("Carol")},
                    },
                    {
                        "position": 2,
                        "title": "Bonus live",
                        "length": 20000,
                        "recording": {"id": "r3", "artist-credit": credit("Dave")},
                    },
                ],
            },
        ],
    }
    proc = sp.Popen(
        ["bash", os.getenv("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, BROWSER="true"),
    )
    browser = pw.chromium.launch()
    page = browser.new_page(viewport=dict(width=1280, height=950))
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    url = proc.stdout.readline().decode().split()[0]

    def api(tool="music", **data):
        with urlopen(
            Request(
                url + "/" + tool + "/api",
                json.dumps(data).encode(),
                headers={"Origin": url, "Content-Type": "application/json"},
            )
        ) as response:
            result = json.load(response)
        assert "error" not in result, result
        return result

    def provider(route):
        action = route.request.post_data_json.get("action")
        if action == "search":
            route.fulfill(
                json={
                    "releases": [
                        dict(id=release["id"], title=release["title"], score=95)
                    ]
                }
            )
        elif action == "release":
            route.fulfill(json=release)
        else:
            route.continue_()

    try:
        api(action="settings", values=dict(roots=[str(library)], locks=["artist"]))
        key = api(action="scan", path=str(library))["job"]
        for _ in range(100):
            job = next(j for j in api("queue", action="list")["jobs"] if j["id"] == key)
            if job["status"] == "completed":
                break
            assert job["status"] in ("queued", "running"), job
            time.sleep(0.05)
        assert job["status"] == "completed"
        page.route("**/music/api", provider)
        page.goto(url)
        choose_tool(page, "music")
        f = page.frame_locator("#frame-music")
        expect(f.locator("#table tr")).to_have_count(4)
        f.locator("#selectMatching").click()
        expect(f.locator("#selection")).to_contain_text("3 selected")
        f.locator("#identify").click()
        f.get_by_text("Search MusicBrainz", exact=True).click()
        f.get_by_text("Compare", exact=True).click()
        assignment = f.get_by_label("Release track assignment")
        expect(assignment).to_have_value(
            "1"
        )  # Finale belongs to disc 2 despite being first in filename order.
        expect(f.locator("#dialogBody")).to_contain_text("2 matched")
        expect(f.locator("#dialogBody")).to_contain_text("1 missing")
        expect(f.locator("#dialogBody")).to_contain_text("duration difference")
        expect(f.get_by_label("Accept title", exact=True)).not_to_be_checked()
        expect(f.get_by_label("Accept artist", exact=True)).to_be_disabled()
        f.get_by_text("Accept all unlocked fields", exact=True).click()
        expect(f.get_by_label("Accept title", exact=True)).to_be_checked()
        assignment.select_option("0")
        expect(f.get_by_label("Release track assignment")).to_have_value("0")
        expect(f.get_by_label("Accept title", exact=True)).not_to_be_checked()
        expect(f.locator("#dialogBody")).to_contain_text("Assignment selected manually")
        f.get_by_label("Release track assignment").select_option("1")
        expect(f.get_by_label("Release track assignment")).to_have_value("1")
        f.get_by_label("Release track assignment").select_option("")
        expect(f.locator("#dialogBody")).to_contain_text("2 missing")
        f.get_by_label("Release track assignment").select_option("1")
        expect(f.locator("#dialogBody")).to_contain_text("1 missing")
        for width in (1280, 375):
            page.set_viewport_size(dict(width=width, height=950))
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth")
        page.set_viewport_size(dict(width=1280, height=950))
        f.get_by_text("Accept all unlocked fields", exact=True).click()
        assert api(action="history")["rows"] == []
        assert all(
            hashlib.sha256(p.read_bytes()).hexdigest() == h for p, h in before.items()
        )
        f.get_by_text("Review accepted release changes", exact=True).click()
        expect(f.locator("#dialogTitle")).to_have_text("Review release changes")
        review = json.loads(f.locator("#dialogBody").inner_text())
        assert len(review["rows"]) == 2
        assert all("artist" not in row["changes"] for row in review["rows"])
        assert api(action="history")["rows"] == []
        f.locator("#confirm").click()
        for _ in range(200):
            history = api(action="history")["rows"]
            if len(history) == 2 and all(r["status"] == "completed" for r in history):
                break
            time.sleep(0.05)
        assert len(history) == 2 and all(r["status"] == "completed" for r in history), (
            history
        )
        noise = library / "noise.flac"
        assert hashlib.sha256(noise.read_bytes()).hexdigest() == before[noise]
        key = api(action="scan", path=str(library))["job"]
        for _ in range(100):
            job = next(j for j in api("queue", action="list")["jobs"] if j["id"] == key)
            if job["status"] == "completed":
                break
            time.sleep(0.05)
        assert job["status"] == "completed", job
        tags = {Path(r["path"]).stem: r["tags"] for r in api(action="list")["rows"]}
        assert tags["a-finale"]["discnumber"] == ["2/2"]
        assert tags["z-opening"]["discnumber"] == ["1/2"]
        assert tags["a-finale"]["artist"] == ["Carol"]
        assert tags["z-opening"]["artist"] == ["Alice"]
        assert not errors, errors
        print(
            "Alignment, manual swaps, missing tracks, field locks and confirmed writes passed"
        )
    finally:
        browser.close()
        proc.terminate()
        proc.wait()
