"""Synthetic footage, real queue and installed/source Scenepack browser controls."""

from browser_helpers import choose_tool

import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    video = root / "shots.mkv"
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=160x90:r=12:d=1",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x90:r=12:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=d=2",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-g",
            "12",
            "-c:a",
            "pcm_s16le",
            video,
        ],
        check=True,
    )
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

    def api(action, tool="scenepack", **data):
        with urlopen(
            Request(
                url + "/" + tool + "/api",
                json.dumps(dict(action=action, **data)).encode(),
                headers={"Origin": url, "Content-Type": "application/json"},
            )
        ) as response:
            result = json.load(response)
        assert "error" not in result, result
        return result

    try:
        page.goto(url)
        choose_tool(page, "scenepack")
        f = page.frame_locator("#frame-scenepack")
        f.locator("#path").fill(str(video))
        f.locator("#load").click()
        expect(f.locator("#status")).to_contain_text("Project saved")
        f.locator("#prepare").click()
        expect(f.locator("#editor")).to_be_visible(timeout=30000)
        expect(f.locator("#position")).to_contain_text("Frame 0")
        f.locator("#frame").fill("11")
        f.locator("#go").click()
        expect(f.locator("#position")).to_contain_text("Frame 11")
        f.locator("#next").click()
        expect(f.locator("#position")).to_contain_text("Frame 12")
        expect(f.locator("#still")).to_be_visible()
        f.locator("#addCut").click()
        expect(f.locator("#clips > div")).to_have_count(2)
        f.locator("#undo").click()
        expect(f.locator("#clips > div")).to_have_count(1)
        f.locator("#redo").click()
        expect(f.locator("#clips > div")).to_have_count(2)
        f.locator("#zoom").fill("4")
        assert f.locator("#timeline").evaluate("e=>e.scrollWidth") > 3000
        f.locator("#characterName").fill("Character A")
        f.locator("#newCharacter").click()
        expect(f.locator("#characters")).to_contain_text("Save name")
        f.locator("#characterSetup").click()
        expect(f.locator("#dialogTitle")).to_have_text(
            "Optional local character analysis"
        )
        expect(f.locator("#dialogBody")).to_contain_text("36.90 MiB")
        f.locator("#close").click()
        f.locator("#characterName").fill("Character B")
        f.locator("#newCharacter").click()
        expect(f.locator("#characters > div")).to_have_count(2)
        f.get_by_role(
            "button", name="Merge into selected character", exact=True
        ).first.click()
        expect(f.locator("#characters > div")).to_have_count(1)

        if os.getenv("MEDIA_TEST_SCENE_MODELS") == "1":
            f.locator("#characterSetup").click()
            f.get_by_role(
                "button", name="Run local character analysis", exact=True
            ).click()
            expect(f.locator("#status")).to_contain_text(
                "Local live analysis completed", timeout=60000
            )
            analysis = next(
                j
                for j in api("list", "queue")["jobs"]
                if j["tool"] == "scenepack" and j["data"]["action"] == "characters"
            )
            assert analysis["status"] == "completed", analysis
            assert "0 appearances" in analysis["result"]["message"], analysis
        f.locator("#selectVisible").click()
        expect(f.locator("#clipCount")).to_contain_text("2 explicitly selected")
        f.locator("#export").click()
        expect(f.locator("#dialogTitle")).to_have_text("Review scene export")
        f.get_by_role("button", name="Confirm scene export", exact=True).click()
        expect(f.locator("#status")).to_contain_text("Exported 2", timeout=30000)
        jobs = api("list", "queue")["jobs"]
        result = next(j for j in jobs if j["data"]["action"] == "export")
        assert result["status"] == "completed", result
        folder = Path(result["result"]["output"])
        manifest = json.loads((folder / "scenes.json").read_text())
        assert len(manifest["clips"]) == 2
        for row in manifest["clips"]:
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-xerror",
                    "-i",
                    folder / row["files"][0],
                    "-f",
                    "null",
                    "-",
                ],
                check=True,
            )
        # Persist edits across a full iframe/server-page reload.
        page.reload()
        choose_tool(page, "scenepack")
        f.locator("#open").click()
        expect(f.locator("#clips > div")).to_have_count(2)
        for width in (375, 1280):
            page.set_viewport_size(dict(width=width, height=1000))
            page.wait_for_timeout(150)
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), width
        assert not errors, errors
        print(
            "Scenepack browser: persistent project, exact-frame controls, cuts/undo, selection, decoded exports and desktop/narrow layouts passed"
        )
    finally:
        browser.close()
        proc.terminate()
        proc.wait(timeout=10)
