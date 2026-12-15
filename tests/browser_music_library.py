"""Full-library selection, album boundaries and saved views in a disposable server."""

from browser_helpers import choose_tool

import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    library = root / "library"
    album = library / "Artist" / "Album" / "Disc 1"
    album.mkdir(parents=True)
    source = root / "source.flac"
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=d=0.02",
            "-metadata",
            "title=Wrong",
            "-metadata",
            "album=Large album",
            "-metadata",
            "artist=Artist",
            "-metadata",
            "genre=Rock",
            "-metadata",
            "date=2026",
            source,
        ],
        check=True,
    )
    for i in range(205):
        shutil.copy2(source, album / f"{i:03}.flac")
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

    def api(tool, **data):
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

    try:
        api("music", action="settings", values=dict(roots=[str(library)]))
        key = api("music", action="scan", path=str(library))["job"]
        for _ in range(300):
            job = next(j for j in api("queue", action="list")["jobs"] if j["id"] == key)
            if job["status"] == "completed":
                break
            assert job["status"] in ("queued", "running"), job
            time.sleep(0.05)
        assert job["status"] == "completed", job
        page.goto(url)
        choose_tool(page, "music")
        f = page.frame_locator("#frame-music")
        expect(f.locator("#table tr")).to_have_count(201)
        f.locator("#selectMatching").click()
        expect(f.locator("#selection")).to_contain_text("205 selected")
        title = (
            f.locator("#editor label")
            .filter(has=f.locator("span", has_text="title"))
            .first.locator("input:not([type=checkbox])")
        )
        title.fill("All 205")
        f.locator("#next").click()
        expect(f.locator("#table tr")).to_have_count(6)
        expect(f.locator("#table input:checked")).to_have_count(5)
        expect(title).to_have_value("All 205")
        f.locator("#review").click()
        expect(f.locator("#dialog")).to_be_visible()
        rows = json.loads(f.locator("#dialogBody").inner_text())
        assert len(rows) == 205 and all(
            r["changes"]["title"] == ["All 205"] for r in rows
        )
        f.locator("#close").click()
        f.locator("#search").fill("204.flac")
        f.locator("#search").blur()
        expect(f.locator("#table tr")).to_have_count(2)
        f.locator("#view").click()
        expect(f.locator("#grid button")).to_have_count(1)
        expect(f.locator("#grid button")).to_contain_text("205")
        f.locator("#clear").click()
        f.locator("#grid button").click()
        expect(f.locator("#selection")).to_contain_text("205 selected")
        f.locator("#clear").click()
        f.locator("#selectAll").click()
        expect(f.locator("#selection")).to_contain_text("205 selected")
        # A saved exact year filter is independent of filename search.
        f.locator("#search").fill("")
        f.locator("#search").blur()
        f.locator("aside details").evaluate("e=>e.open=true")
        f.locator("#browse").select_option("year")
        f.locator("#facets button").filter(has_text="2026").click()
        expect(f.locator("#activeFilters")).to_contain_text("year: 2026")
        f.locator("#sort").select_option("album")
        page.reload()
        choose_tool(page, "music")
        expect(f.locator("#sort")).to_have_value("album")
        expect(f.locator("#view")).to_have_text("Table")
        expect(f.locator("#activeFilters")).to_contain_text("year: 2026")
        for width in (1280, 375):
            page.set_viewport_size(dict(width=width, height=950))
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth")
        assert not errors, errors
        assert api("music", action="history")["rows"] == []
        print(
            "Library-wide selection, albums and persistent view browser checks passed"
        )
    finally:
        browser.close()
        proc.terminate()
        proc.wait()
