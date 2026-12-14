"""Disposable-library interactions through the real dashboard."""

import json, os, subprocess as sp, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    library = root / "library"
    library.mkdir()
    for name in ("one", "two"):
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=0.3",
                "-metadata",
                "title=Wrong",
                library / (name + ".flac"),
            ],
            check=True,
        )
    proc = sp.Popen(
        ["bash", os.getenv("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, BROWSER="true"),
    )
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    url = proc.stdout.readline().decode().split()[0]

    def api(action, **data):
        req = Request(
            url + "/music/api",
            json.dumps(dict(action=action, **data)).encode(),
            headers={"Origin": url, "Content-Type": "application/json"},
        )
        with urlopen(req) as response:
            r = json.load(response)
        assert "error" not in r, r
        return r

    try:
        api("settings", values=dict(roots=[str(library)]))
        api("scan", path=str(library))
        for _ in range(100):
            if api("list")["total"] == 2:
                break
            time.sleep(0.1)
        page.goto(url)
        page.select_option("#nav", "music")
        f = page.frame_locator("#frame-music")
        f.locator("table tr").last.wait_for()
        f.locator("#selectAll").click()
        title = (
            f.locator("#editor label")
            .filter(has=f.locator("span", has_text="title"))
            .first
        )
        title.locator("input:not([type=checkbox])").fill("Correct")
        f.locator("#review").click()
        f.locator("#confirm").click()
        for _ in range(100):
            if api("history")["rows"] and all(
                r["status"] == "completed" for r in api("history")["rows"]
            ):
                break
            time.sleep(0.1)
        assert len(api("history")["rows"]) == 2
        api("scan", path=str(library))
        for _ in range(100):
            if all(r["tags"].get("title") == ["Correct"] for r in api("list")["rows"]):
                break
            time.sleep(0.1)
        f.locator("#refresh").click()
        f.locator("#flag").select_option("duplicates")
        f.locator("#play").click()
        f.locator("#player").wait_for()
        for width in [1280, 375]:
            page.set_viewport_size(dict(width=width, height=900))
            page.wait_for_timeout(200)
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), width
        assert not errors, errors
        print("Music library browser checks passed")
    finally:
        browser.close()
        proc.terminate()
        proc.wait()
