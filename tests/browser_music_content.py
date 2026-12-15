"""Disposable artwork, timing and batch enrichment browser acceptance."""

from browser_helpers import choose_tool

import base64
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import Request, urlopen

from mutagen.flac import FLAC, Picture
from playwright.sync_api import sync_playwright, expect


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    library = root / "library"
    library.mkdir()
    front = root / "front.png"
    back = root / "back.jpg"
    replacement = root / "replacement.png"
    for path, size, color in (
        (front, "600x400", "red"),
        (back, "100x100", "blue"),
        (replacement, "1300x700", "green"),
    ):
        sp.run(["magick", "-size", size, "xc:" + color, path], check=True)
    (library / "cover.png").write_bytes(replacement.read_bytes())
    files = []
    for name in ("one", "two"):
        path = library / (name + ".flac")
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
                "title=Song",
                "-metadata",
                "artist=Artist",
                "-metadata",
                "album=Album",
                path,
            ],
            check=True,
        )
        raw = FLAC(path)
        for image, mime, kind in ((front, "image/png", 3), (back, "image/jpeg", 4)):
            pic = Picture()
            pic.data = image.read_bytes()
            pic.mime = mime
            pic.type = kind
            raw.add_picture(pic)
        raw["lyrics"] = ["你好\nمرحبا 🌍"]
        raw["syncedlyrics"] = [
            "[00:00.200]Intro <00:00.200>你好 <00:00.400>世界\n[00:01.200]مرحبا 🌍\n[00:02.200]End"
        ]
        raw.save()

    def hashes():
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}

    initial = hashes()
    proc = sp.Popen(
        ["bash", os.getenv("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, BROWSER="true"),
    )
    browser = pw.chromium.launch()
    page = browser.new_page(viewport=dict(width=1280, height=950))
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

    def scan():
        key = api("scan", path=str(library))["job"]
        for _ in range(200):
            job = next(j for j in api("list", "queue")["jobs"] if j["id"] == key)
            if job["status"] == "completed":
                return
            assert job["status"] in ("running", "queued"), job
            time.sleep(0.05)
        raise AssertionError(job)

    def writes(count):
        for _ in range(200):
            rows = api("history")["rows"]
            if len(rows) == count and all(
                r["status"] in ("completed", "restored") for r in rows
            ):
                return
            time.sleep(0.05)
        raise AssertionError(rows)

    try:
        api("settings", values=dict(roots=[str(library)]))
        scan()
        prepared = api(
            "art_prepare", data=base64.b64encode(replacement.read_bytes()).decode()
        )
        results = [
            dict(
                id=1,
                trackName="Instrumental",
                artistName="Artist",
                albumName="Album",
                duration=3,
                instrumental=True,
                plainLyrics=None,
                syncedLyrics=None,
            ),
            dict(
                id=2,
                trackName="Translated song",
                artistName="Artist",
                albumName="Album",
                duration=3,
                instrumental=False,
                plainLyrics="Bonjour\n你好 🌍",
                syncedLyrics="[00:00.100]Bonjour\n[00:01.000]你好 🌍",
            ),
        ]

        def fixture(route):
            data = route.request.post_data_json
            if data["action"] == "lyrics":
                route.fulfill(json=results)
            elif data["action"] == "commons_art":
                route.fulfill(
                    json=dict(
                        images=[
                            dict(
                                title="Artwork fixture",
                                source="Wikimedia Commons",
                                image="https://example.org/art.png",
                                width=1300,
                                height=700,
                                bytes=replacement.stat().st_size,
                                mime="image/png",
                                license="CC0",
                                attribution="Synthetic fixture",
                                sourceUrl="https://example.org/source",
                            )
                        ]
                    )
                )
            elif data["action"] == "art_import_url":
                route.fulfill(json=dict(prepared, source=data["url"]))
            else:
                route.continue_()

        page.route("**/music/api", fixture)
        page.goto(url)
        choose_tool(page, "music")
        f = page.frame_locator("#frame-music")
        expect(f.locator("#table tr")).to_have_count(3)
        f.locator("#selectMatching").click()
        expect(f.locator("#selection")).to_contain_text("2 selected")
        f.locator("#covers").click()
        expect(
            f.get_by_role("heading", name="Artwork Manager", exact=True)
        ).to_be_visible()
        expect(f.locator("#artGallery")).to_contain_text("600 × 400")
        f.locator("#enrichWorkspace").evaluate(
            """(node,data)=>{
            const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));
            const clip=new DataTransfer();clip.items.add(new File([bytes],'clipboard.png',{type:'image/png'}));
            document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clip,bubbles:true}));
        }""",
            base64.b64encode(replacement.read_bytes()).decode(),
        )
        expect(f.locator("#artComparison")).to_contain_text("1300 × 700")
        f.get_by_label("Import images", exact=True).set_input_files(replacement)
        expect(f.locator("#artComparison")).to_contain_text("1300 × 700")
        f.get_by_label("Square crop", exact=True).check()
        f.get_by_label("Crop horizontal framing", exact=True).evaluate("e=>e.value=1")
        f.get_by_label("Maximum pixels (0 preserves resolution)", exact=True).fill(
            "300"
        )
        f.get_by_label("Artwork output format", exact=True).select_option("png")
        f.get_by_role("button", name="Preview crop and compression", exact=True).click()
        expect(f.locator("#artComparison")).to_contain_text("300 × 300")
        f.get_by_label("Apply new artwork to", exact=True).select_option("selection")
        f.get_by_role(
            "button", name="Stage replacement of this artwork type", exact=True
        ).click()
        expect(f.locator("#artProjection > div")).to_have_count(2)
        f.locator("#artProjection > div").nth(1).get_by_role(
            "button", name="Move image up", exact=True
        ).click()
        expect(f.locator("#artProjection > div").first).to_contain_text("Back cover")
        f.locator("#artProjection > div").first.get_by_role(
            "button", name="Remove individual image", exact=True
        ).click()
        expect(f.locator("#artProjection > div")).to_have_count(1)
        assert hashes() == initial and api("history")["rows"] == []
        # Both manual URL imports and keyless provider metadata are offline fixtures.
        f.get_by_label("Image URL", exact=True).fill("https://example.org/art.png")
        f.get_by_role("button", name="Import URL (online)", exact=True).click()
        expect(f.locator("#artComparison")).to_contain_text("1300 × 700")
        f.get_by_label("Artwork provider", exact=True).select_option("commons")
        f.get_by_label("Artwork search", exact=True).fill("Synthetic artist")
        f.get_by_role(
            "button",
            name="Find artwork and higher-resolution options (online)",
            exact=True,
        ).click()
        expect(f.locator("#enrichWorkspace")).to_contain_text("CC0")
        f.get_by_role("button", name="Full-size preview", exact=True).first.click()
        f.get_by_label("Preview zoom", exact=True).evaluate(
            "e=>{e.value=2;e.dispatchEvent(new Event('input'))}"
        )
        expect(
            f.get_by_role("img", name="Full-resolution artwork", exact=True)
        ).to_have_css("width", "1200px")
        for width in (1280, 375):
            page.set_viewport_size(dict(width=width, height=950))
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), (
                "artwork",
                width,
            )
        page.set_viewport_size(dict(width=1280, height=950))
        f.get_by_role("button", name="Review staged changes", exact=True).click()
        f.get_by_label(
            "Remove individual image · " + str(files[0]), exact=True
        ).uncheck()
        f.get_by_role("button", name="Review selected improvements", exact=True).click()
        expect(f.locator("#dialog")).to_be_visible()
        expect(f.locator("#dialogTitle")).to_have_text(
            "Review artwork, lyrics and sidecars"
        )
        assert hashes() == initial and api("history")["rows"] == []
        f.locator("#confirm").click()
        writes(2)
        scan()
        raw = FLAC(files[0])
        assert len(raw.pictures) == 2 and raw.pictures[0].type == 4
        assert raw.pictures[0].data == back.read_bytes()
        after_art = hashes()
        print("Artwork browser workflow passed", flush=True)
        f.get_by_role("button", name="Back to library", exact=True).click()
        f.locator("#refresh").click()
        f.locator("#lyricManager").click()
        expect(f.get_by_label("Synchronised LRC", exact=True)).to_have_value(
            re.compile("你好")
        )
        txt = root / "lyrics.txt"
        txt.write_text("你好\nمرحبا 🌍\nЗдравствуйте", encoding="utf8")
        f.get_by_label("Import TXT or LRC", exact=True).set_input_files(txt)
        expect(f.get_by_label("Plain lyrics", exact=True)).to_have_value(
            txt.read_text()
        )
        with page.expect_download() as plain_export:
            f.get_by_role("button", name="Export TXT", exact=True).click()
        assert Path(plain_export.value.path()).read_text() == txt.read_text()
        lrc = root / "import.lrc"
        lrc.write_text(FLAC(files[0])["syncedlyrics"][0], encoding="utf8")
        f.get_by_label("Import TXT or LRC", exact=True).set_input_files(lrc)
        expect(f.get_by_label("Synchronised LRC", exact=True)).to_have_value(
            lrc.read_text()
        )
        first = f.get_by_label("Timestamp for line 1", exact=True)
        expect(first).to_have_value("0.2")
        f.get_by_label("Global offset in seconds", exact=True).fill("0.1")
        f.get_by_role("button", name="Apply global timing offset", exact=True).click()
        expect(first).to_have_value("0.3")
        assert "Intro " in f.get_by_label("Synchronised LRC", exact=True).input_value()
        f.get_by_role("button", name="Undo lyrics edit", exact=True).click()
        expect(first).to_have_value("0.2")
        f.get_by_role("button", name="Redo lyrics edit", exact=True).click()
        expect(first).to_have_value("0.3")
        f.get_by_label("Timestamp for line 2", exact=True).fill("0.1")
        f.get_by_label("Timestamp for line 2", exact=True).blur()
        expect(f.locator("#lyricErrors")).to_contain_text("out of order")
        f.get_by_role("button", name="Undo lyrics edit", exact=True).click()
        expect(f.get_by_label("Timestamp for line 2", exact=True)).to_have_value("1.3")
        # Drag a real timing marker from 0.3s to 0.5s.
        canvas = f.locator(".timing-wave canvas").last
        canvas.scroll_into_view_if_needed()
        box = canvas.bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.3 / 3, box["y"] + 25)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] * 0.5 / 3, box["y"] + 25, steps=6)
        page.mouse.up()
        for _ in range(100):
            if abs(float(first.input_value()) - 0.5) < 0.02:
                break
            page.wait_for_timeout(20)
        assert abs(float(first.input_value()) - 0.5) < 0.02
        f.get_by_label("Timestamp shortcut", exact=True).fill("F7")
        f.get_by_label("Timestamp shortcut", exact=True).blur()
        f.locator("#player").evaluate("e=>{e.pause();e.currentTime=.6}")
        f.get_by_label("Line to timestamp", exact=True).fill("2")
        page.keyboard.press("F7")
        expect(f.get_by_label("Timestamp for line 2", exact=True)).to_have_value("0.6")
        expect(f.get_by_label("Line to timestamp", exact=True)).to_have_value("3")
        f.get_by_label("Lyrics playback speed", exact=True).fill("0.75")
        f.get_by_label("Lyrics playback speed", exact=True).blur()
        assert f.locator("#player").evaluate(
            "e=>e.preservesPitch && e.playbackRate===.75"
        )
        f.get_by_label("First line to loop", exact=True).fill("1")
        f.get_by_label("Last line to loop", exact=True).fill("1")
        f.get_by_label("Loop selected lines", exact=True).check()
        f.get_by_role("button", name="Preview edited lyrics", exact=True).click()
        page.wait_for_timeout(400)
        assert 0.45 <= f.locator("#player").evaluate("e=>e.currentTime") < 0.7
        f.locator("#player").evaluate("e=>e.pause()")
        f.get_by_label("Loop selected lines", exact=True).uncheck()
        f.get_by_role("button", name="Search LRCLIB (online)", exact=True).click()
        expect(f.locator("#enrichWorkspace")).to_contain_text("Instrumental")
        f.get_by_role("button", name="Compare lyrics candidate", exact=True).nth(
            1
        ).click()
        f.get_by_role(
            "button", name="Use suggested synchronised lyrics", exact=True
        ).click()
        expect(f.get_by_label("Synchronised LRC", exact=True)).to_have_value(
            results[1]["syncedLyrics"]
        )
        f.get_by_role("button", name="Use suggested plain lyrics", exact=True).click()
        with page.expect_download() as exported:
            f.get_by_role("button", name="Export LRC", exact=True).click()
        assert Path(exported.value.path()).read_text() == results[1]["syncedLyrics"]
        f.get_by_role("button", name="Stage embedded lyrics", exact=True).click()
        f.get_by_role("button", name="Stage lyrics sidecar", exact=True).click()
        for width in (1280, 375):
            page.set_viewport_size(dict(width=width, height=950))
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), (
                "lyrics",
                width,
            )
        page.set_viewport_size(dict(width=1280, height=950))
        assert hashes() == after_art and len(api("history")["rows"]) == 2
        f.get_by_role("button", name="Review staged changes", exact=True).click()
        f.get_by_role("button", name="Review selected improvements", exact=True).click()
        expect(f.locator("#dialog")).to_be_visible()
        expect(f.locator("#dialogTitle")).to_have_text(
            "Review artwork, lyrics and sidecars"
        )
        assert ".lrc" in f.locator("#dialogBody").inner_text()
        f.locator("#confirm").click()
        writes(3)
        assert files[0].with_suffix(".lrc").read_text() == results[1]["syncedLyrics"]
        scan()
        assert (
            api("lyrics_read", path=str(files[0]))["sidecar"]
            == results[1]["syncedLyrics"]
        )
        f.get_by_role("button", name="Back to library", exact=True).click()
        page.on("dialog", lambda d: d.accept())
        f.locator("#history").click()
        f.get_by_role("button", name="Restore original", exact=True).first.click()
        expect(f.locator("#dialog")).not_to_be_visible()
        assert hashes() == after_art and not files[0].with_suffix(".lrc").exists()
        scan()
        f.locator("#refresh").click()
        f.locator("#play").click()
        expect(f.locator("#lyric")).to_contain_text("你好", timeout=12000)
        assert "<00:" not in f.locator("#lyric").inner_text()
        f.locator("#player").evaluate("e=>e.pause()")
        f.locator("#enrichment").click()
        f.get_by_label("Enrichment scope", exact=True).select_option("library")
        f.get_by_role("button", name="Scan for enrichment", exact=True).click()
        expect(f.locator("#enrichWorkspace")).to_contain_text(
            "low_resolution_artwork", timeout=20000
        )
        expect(
            f.get_by_role("button", name="Preview suggested artwork", exact=True).first
        ).to_be_visible()
        f.get_by_role(
            "button", name="Preview suggested artwork", exact=True
        ).first.click()
        expect(f.locator("#artComparison")).to_contain_text(
            "Higher-resolution replacement candidate"
        )
        assert hashes() == after_art and len(api("history")["rows"]) == 3
        assert not errors, errors
        print(
            "Artwork operations, timing controls, Unicode sidecars, restoration and read-only batch browser checks passed"
        )
    finally:
        browser.close()
        proc.terminate()
        proc.wait()
