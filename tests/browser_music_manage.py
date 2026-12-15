"""Disposable organisation/preferences/draft/recovery and enhanced timing acceptance."""

from browser_helpers import choose_tool

import hashlib
import json
import os
import re
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    library = root / "library"
    library.mkdir()
    files = []
    for name, ext in [("One", "flac"), ("Two", "flac"), ("Words", "mp3")]:
        path = library / (name + "." + ext)
        files.append(path)
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=3",
                "-metadata",
                "title=" + name,
                "-metadata",
                "artist=Artist",
                "-metadata",
                "album=Album",
                path,
            ],
            check=True,
        )
    original = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    proc = sp.Popen(
        ["bash", os.getenv("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, BROWSER="true"),
    )
    browser = pw.chromium.launch()
    page = browser.new_page(viewport=dict(width=1280, height=1000))
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    url = proc.stdout.readline().decode().split()[0]

    def api(action, tool="music", **data):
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

    def wait_job(key):
        for _ in range(300):
            job = next(j for j in api("list", "queue")["jobs"] if j["id"] == key)
            if job["status"] == "completed":
                return
            assert job["status"] in ("running", "queued"), job
            time.sleep(0.05)
        raise AssertionError(job)

    def enter():
        page.goto(url)
        choose_tool(page, "music")
        expect(f.locator("#table tr")).to_have_count(4)

    def narrow():
        for width in (375, 1280):
            page.set_viewport_size(dict(width=width, height=1000))
            page.wait_for_timeout(100)
            assert not f.locator("body").evaluate("e=>e.scrollWidth > innerWidth"), (
                width
            )

    f = page.frame_locator("#frame-music")
    try:
        api("settings", values=dict(roots=[str(library)], scanOnStart=False))
        wait_job(api("scan", path=str(library))["job"])
        enter()
        f.locator("#selectMatching").click()
        title = (
            f.locator("#editor label")
            .filter(has=f.locator("span", has_text="title"))
            .first.locator("input:not([type=checkbox])")
        )
        title.fill("Saved draft 🌍")
        page.wait_for_timeout(500)
        enter()
        expect(title).to_have_value("Saved draft 🌍")
        assert api("draft_load", key="metadata")["value"]["draft"]["title"]
        # Preferences round-trip is reviewed and contains no credentials.
        f.locator("#settings").click()
        f.get_by_label("Preferred release countries", exact=True).fill("GB\nJP")
        f.get_by_label("Preferred release languages", exact=True).fill("eng\njpn")
        f.get_by_label("Preview expiration days", exact=True).fill("9")
        f.get_by_role("button", name="Save music preferences", exact=True).click()
        expect(f.locator("#status")).to_contain_text("preferences saved")
        with page.expect_download() as download:
            f.get_by_role("button", name="Export music preferences", exact=True).click()
        package = json.loads(Path(download.value.path()).read_text())
        assert package["settings"]["countries"] == ["GB", "JP"]
        package["settings"]["countries"] = ["US"]
        imported = root / "preferences.json"
        imported.write_text(json.dumps(package))
        f.get_by_label("Import music preferences", exact=True).set_input_files(imported)
        expect(f.locator("#dialogTitle")).to_have_text("Review preference import")
        assert api("settings")["countries"] == ["GB", "JP"]
        f.get_by_role("button", name="Apply imported preferences", exact=True).click()
        expect(f.get_by_label("Preferred release countries", exact=True)).to_have_value(
            "US"
        )
        narrow()
        f.get_by_role("button", name="Organisation workspace", exact=True).click()
        f.get_by_label("Organisation scope", exact=True).select_option("library")
        f.get_by_label("Filename and folder template", exact=True).fill(
            "Sorted/{artist}/{album}/{title}"
        )
        f.get_by_label("Preset name", exact=True).fill("Library")
        f.get_by_role("button", name="Save organisation preset", exact=True).click()
        expect(f.get_by_label("Organisation preset", exact=True)).not_to_have_value("")
        f.get_by_role(
            "button", name="Duplicate organisation preset", exact=True
        ).click()
        expect(f.get_by_label("Preset name", exact=True)).to_have_value("Library copy")
        f.get_by_role("button", name="Delete organisation preset", exact=True).click()
        expect(f.get_by_label("Organisation preset", exact=True)).to_have_value("")
        f.get_by_role("button", name="Preview organisation", exact=True).click()
        expect(f.locator("#organisationPreview")).to_contain_text(
            "Sorted/Artist/Album/One.flac"
        )
        assert original == {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        }
        narrow()
        f.get_by_role("button", name="Review organisation", exact=True).click()
        expect(f.locator("#dialogTitle")).to_have_text("Review organisation changes")
        f.locator("#confirm").click()
        for _ in range(300):
            rows = api("history")["rows"]
            if len(rows) == 3 and all(r["status"] == "completed" for r in rows):
                break
            time.sleep(0.05)
        assert len(rows) == 3 and all(r["status"] == "completed" for r in rows), rows
        f.get_by_role("button", name="Operation recovery", exact=True).click()
        f.get_by_label("Include completed operations", exact=True).check()
        f.get_by_role("button", name="Inspect operation", exact=True).first.click()
        expect(
            f.get_by_role("button", name="Restore original files", exact=True)
        ).to_be_visible()
        narrow()
        f.get_by_role("button", name="Restore original files", exact=True).click()
        expect(f.locator("#dialogTitle")).to_have_text("Confirm operation restore")
        f.get_by_role("button", name="Confirm restore", exact=True).click()
        for _ in range(200):
            if any(r["status"] == "restored" for r in api("history")["rows"]):
                break
            time.sleep(0.05)
        for row in api("history")["rows"]:
            if row["status"] != "restored":
                wait_job(
                    api("recover", id=row["id"], mode="restore", confirm=True)["job"]
                )
        assert original == {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        }
        # Empty-directory cleanup is a separate explicit action.
        f.get_by_role("button", name="Organisation workspace", exact=True).click()
        f.get_by_role("button", name="Review empty directories", exact=True).click()
        assert (library / "Sorted").is_dir()
        f.get_by_role(
            "button", name="Confirm removal of selected empty directories", exact=True
        ).click()
        expect(f.locator("#status")).to_contain_text("empty directories removed")
        assert not (library / "Sorted").exists()
        # Native language frames and word edits only stage content until reviewed.
        api("draft_delete", key="metadata")
        enter()
        f.locator("body").evaluate(
            "() => {selected = new Set(["
            + json.dumps(str(files[-1]))
            + "]); editor();}"
        )
        f.locator("#lyricManager").click()
        f.get_by_label("Synchronised LRC", exact=True).fill(
            "[00:00.100]Hello 世界\n[00:02.000]مرحبا 🌍"
        )
        f.get_by_role(
            "button", name="Estimate initial word timings", exact=True
        ).click()
        expect(
            f.get_by_label("Timestamp for word 1 of line 1", exact=True)
        ).to_be_visible()
        f.get_by_label("Timestamp for word 2 of line 1", exact=True).fill("0.9")
        f.get_by_label("Timestamp for word 2 of line 1", exact=True).dispatch_event(
            "change"
        )
        expect(f.get_by_label("Synchronised LRC", exact=True)).to_have_value(
            re.compile("<00:00.900>")
        )
        f.get_by_role("button", name="Save lyrics draft now", exact=True).click()
        f.get_by_text("Native ID3 language and timing frames", exact=True).click()
        f.get_by_label("Write native synced frame", exact=True).check()
        f.get_by_label("Native synced language", exact=True).fill("jpn")
        f.get_by_role(
            "button", name="Stage selected native language frames", exact=True
        ).click()
        f.get_by_role("button", name="Review staged changes", exact=True).click()
        expect(f.locator("#enrichWorkspace")).to_contain_text(
            "Native ID3 language frames"
        )
        assert original == {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        }
        enter()
        f.locator("#lyricManager").click()
        expect(f.get_by_label("Synchronised LRC", exact=True)).to_have_value(
            re.compile("<00:00.900>")
        )
        narrow()
        assert not errors, errors
        print(
            "Music management browser checks passed: organisation, preferences, persistent drafts, recovery, empty directories, native staging and word timing at desktop/375px"
        )
    except Exception:
        print("Browser errors:", errors)
        print("Music status:", f.locator("#status").inner_text())
        raise
    finally:
        browser.close()
        proc.terminate()
        proc.wait(timeout=10)
