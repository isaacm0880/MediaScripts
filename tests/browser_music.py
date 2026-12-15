"""Disposable-library interactions through the real dashboard."""

from browser_helpers import choose_tool

import json, os, subprocess as sp, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright, expect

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
    # Keep the initial facets request outstanding while selection and typing
    # happen. A late response must not rebuild the editor and erase the draft.
    page.add_init_script("""(() => {
        const original = window.fetch;
        window.fetch = async (...args) => {
            const response = await original(...args);
            if (String(args[0]).endsWith('/music/api') &&
                JSON.parse(args[1]?.body || '{}').action === 'facets')
                await new Promise(resolve => setTimeout(resolve, 750));
            return response;
        };
    })();""")
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    url = proc.stdout.readline().decode().split()[0]

    def request(tool, action, **data):
        req = Request(
            url + "/" + tool + "/api",
            json.dumps(dict(action=action, **data)).encode(),
            headers={"Origin": url, "Content-Type": "application/json"},
        )
        with urlopen(req) as response:
            r = json.load(response)
        assert "error" not in r, r
        return r

    def api(action, **data):
        return request("music", action, **data)

    def scan():
        job = api("scan", path=str(library))["job"]
        for _ in range(100):
            row = next(r for r in request("queue", "list")["jobs"] if r["id"] == job)
            if row["status"] == "completed":
                return
            assert row["status"] in ("queued", "running"), row
            time.sleep(0.1)
        raise AssertionError("Disposable library scan timed out")

    try:
        api("settings", values=dict(roots=[str(library)]))
        scan()
        assert api("list")["total"] == 2
        page.goto(url)
        choose_tool(page, "music")
        f = page.frame_locator("#frame-music")
        expect(f.locator("#table tr")).to_have_count(3)
        f.locator("#selectAll").click()
        expect(f.locator("#table input:checked")).to_have_count(2)
        title = (
            f.locator("#editor label")
            .filter(has=f.locator("span", has_text="title"))
            .first
        )
        title.locator("input:not([type=checkbox])").fill("Correct")
        page.wait_for_timeout(900)
        expect(title.locator("input:not([type=checkbox])")).to_have_value("Correct")
        f.locator("#review").click()
        expect(f.locator("#dialogTitle")).to_have_text(
            "Review every file before writing"
        )
        assert '"Correct"' in f.locator("#dialogBody").inner_text()
        f.locator("#confirm").click()
        for _ in range(100):
            if api("history")["rows"] and all(
                r["status"] == "completed" for r in api("history")["rows"]
            ):
                break
            time.sleep(0.1)
        assert len(api("history")["rows"]) == 2
        assert all(r["status"] == "completed" for r in api("history")["rows"])
        scan()
        assert all(r["tags"].get("title") == ["Correct"] for r in api("list")["rows"])
        f.locator("#refresh").click()
        f.locator("#flag").select_option("duplicates")
        f.locator("#play").click()
        f.locator("#player").wait_for()
        expect(f.locator("#now")).to_have_text("Correct")
        expect(f.locator("#player")).to_have_js_property("ended", True)
        for width in [1280, 375]:
            page.set_viewport_size(dict(width=width, height=900))
            page.wait_for_timeout(200)
            assert not f.locator("body").evaluate("e=>e.scrollWidth>innerWidth"), width
        page.set_viewport_size(dict(width=1280, height=1000))
        page.on("dialog", lambda d: d.accept())
        f.locator("#history").click()
        f.locator("#dialogBody button", has_text="Restore original").first.click()
        assert any(r["status"] == "restored" for r in api("history")["rows"])
        scan()
        f.locator("#refresh").click()
        expect(f.locator("#table tr")).to_have_count(3)

        def provider_fixture(route):
            d = route.request.post_data_json
            if d.get("action") == "search":
                route.fulfill(
                    json=dict(
                        **{
                            (
                                "recordings"
                                if d.get("kind") == "recording"
                                else "releases"
                            ): [
                                dict(
                                    id="11111111-1111-1111-1111-111111111111",
                                    title="Synthetic Album",
                                    score=96,
                                    country="GB",
                                )
                            ]
                        }
                    )
                )
            elif d.get("action") == "release":
                route.fulfill(
                    json={
                        "id": "11111111-1111-1111-1111-111111111111",
                        "title": "Synthetic Album",
                        "artist-credit": [
                            {"name": "Test Artist", "artist": {"name": "Test Artist"}}
                        ],
                        "media": [
                            {
                                "position": 1,
                                "track-count": 2,
                                "tracks": [
                                    {
                                        "position": 1,
                                        "title": "Wrong",
                                        "recording": {"id": "r1", "title": "Wrong"},
                                    },
                                    {
                                        "position": 2,
                                        "title": "Correct",
                                        "recording": {"id": "r2", "title": "Correct"},
                                    },
                                ],
                            }
                        ],
                    }
                )
            else:
                route.continue_()

        page.route("**/music/api", provider_fixture)
        f.locator("#identify").click()
        f.get_by_text("Search MusicBrainz", exact=True).click()
        # Changing the next search's type must not reinterpret existing releases.
        f.locator("#dialogBody select").select_option("recording")
        f.get_by_text("Compare", exact=True).click()
        f.get_by_text("Accept all unlocked fields", exact=True).click()
        f.get_by_text("Review accepted release changes", exact=True).click()
        expect(f.locator("#dialogTitle")).to_have_text("Review release changes")
        assert "Synthetic Album" in f.locator("#dialogBody").inner_text()
        f.locator("#close").click()
        f.locator("#search").fill("one.flac")
        f.locator("#search").press("Enter")
        f.locator("#search").blur()
        expect(f.locator("#table tr")).to_have_count(2)
        f.locator("#review").click()
        expect(f.locator("#dialog")).to_be_visible()
        assert "two.flac" in f.locator("#dialogBody").inner_text()
        f.locator("#close").click()
        f.locator("#clear").click()
        f.locator("#selectAll").click()
        f.locator("#identify").click()
        f.locator("#dialogBody select").select_option("recording")
        f.get_by_text("Search MusicBrainz", exact=True).click()
        expect(
            f.get_by_text("Choose an album release to find artwork.", exact=True)
        ).to_be_visible()
        expect(f.get_by_text("Available artwork", exact=True)).to_have_count(0)
        f.get_by_text("Compare", exact=True).click()
        expect(f.get_by_text("Accept all unlocked fields", exact=True)).to_be_visible()
        f.locator("#close").click()
        f.locator("#sort").select_option("album")
        # Wait for settings before reloading, so this verifies persistence.
        for _ in range(100):
            if api("settings").get("sort") == "album":
                break
            time.sleep(0.05)
        f.locator("#direction").click()
        for _ in range(100):
            if api("settings").get("desc") is True:
                break
            time.sleep(0.05)
        assert api("settings").get("desc") is True
        page.reload()
        choose_tool(page, "music")
        expect(f.locator("#sort")).to_have_value("album")
        expect(f.locator("#direction")).to_have_text("↓")
        assert not errors, errors
        print("Music library browser checks passed")
    finally:
        browser.close()
        proc.terminate()
        proc.wait()
