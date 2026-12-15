"""Actual queued Workbench exports/previews/presets using disposable footage only."""

from browser_helpers import choose_tool

import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    source = root / "sample.mkv"
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:r=12:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=d=2",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            source,
        ],
        check=True,
    )
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    proc = sp.Popen(
        ["bash", os.getenv("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, BROWSER="true"),
    )
    url = proc.stdout.readline().decode().split()[0]
    browser = pw.chromium.launch()
    page = browser.new_page(viewport=dict(width=1280, height=1000))
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def api(action, tool="queue", **data):
        with urlopen(
            Request(
                url + "/" + tool + "/api",
                json.dumps(dict(action=action, **data)).encode(),
                headers={"Origin": url, "Content-Type": "application/json"},
            )
        ) as r:
            result = json.load(r)
        assert "error" not in result, result
        return result

    try:
        page.goto(url)
        choose_tool(page, "video")
        f = page.frame_locator("#frame-video")
        f.locator("#path").fill(str(source))
        f.locator("#load").click()
        expect(f.locator("#metadata")).to_contain_text("h264")
        f.locator("#operation").select_option("compress")
        f.get_by_label("Target MiB", exact=True).fill(".15")
        f.get_by_label("Audio kbps per track", exact=True).fill("64")
        f.locator("#review").click()
        expect(f.locator("#reviewBody")).to_contain_text("Two-pass CPU")
        assert len(list(root.glob("sample - compress*"))) == 0
        f.locator("#confirm").click()
        expect(f.locator("#status")).to_contain_text(
            "completed to a new output folder", timeout=30000
        )
        job = next(j for j in api("list")["jobs"] if j["tool"] == "video")
        assert job["status"] == "completed", job
        folder = Path(job["result"]["output"])
        output = next(folder.glob("*.mp4"))
        assert output.stat().st_size <= int(0.15 * 1048576)
        sp.run(
            ["ffmpeg", "-v", "error", "-xerror", "-i", output, "-f", "null", "-"],
            check=True,
        )
        api("preset", id=job["id"], name="Small upload")
        preset = api("list")["presets"]["Small upload"]
        assert "id" not in preset["data"] and "path" not in preset["data"], preset
        page.reload()
        choose_tool(page, "video")
        f.locator("#path").fill(str(source))
        f.locator("#operation").select_option("proxy")
        f.locator("#presets").select_option("Small upload")
        f.locator("#applyPreset").click()
        expect(f.locator("#operation")).to_have_value("compress")
        expect(f.get_by_label("Target MiB", exact=True)).to_have_value("0.15")
        f.locator("#operation").select_option("aspect")
        f.get_by_label("Preview seconds", exact=True).fill("0.5")
        f.locator("#review").click()
        f.locator("#confirm").click()
        expect(f.locator("#preview img")).to_have_count(2, timeout=30000)
        expect(f.locator("#preview img").nth(1)).to_have_js_property("complete", True)
        assert f.locator("#preview img").nth(1).evaluate("i=>i.naturalWidth") > 0
        for width in (375, 1280):
            page.set_viewport_size(dict(width=width, height=1000))
            page.wait_for_timeout(150)
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), width
        assert hashlib.sha256(source.read_bytes()).hexdigest() == original
        assert not errors, errors
        print(
            "Video Workbench browser: inspected source, reviewed sized export, decoded result, reusable safe preset, before/after preview and desktop/narrow layouts passed"
        )
    finally:
        browser.close()
        proc.terminate()
        proc.wait(timeout=10)
