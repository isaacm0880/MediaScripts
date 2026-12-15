"""Optional end-to-end checks from the repository root. Requires Playwright Chromium."""

from browser_helpers import choose_tool

import os, subprocess as sp, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    p = sp.Popen(
        ["bash", os.environ.get("MEDIA_TEST_DASHBOARD", "bin/media-tools-web")],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        env=dict(
            os.environ,
            BROWSER="true",
            XDG_STATE_HOME=tmp,
            XDG_CONFIG_HOME=tmp,
            HOME=tmp,
            U2NET_HOME=os.environ.get("U2NET_HOME", str(Path.home() / ".u2net")),
            MEDIA_AI_PYTHON=os.environ.get(
                "MEDIA_AI_PYTHON",
                str(Path.home() / ".local/share/media-tools/ai/bin/python"),
            ),
        ),
    )
    try:
        url = p.stdout.readline().decode().split()[0]
        page.goto(url)
        for width in [1280, 375]:
            page.set_viewport_size(dict(width=width, height=820))
            for tool in page.locator("#nav option").evaluate_all(
                "(opts)=>opts.map(o=>o.value)"
            ):
                choose_tool(page, tool)
                page.wait_for_timeout(100)
                assert not page.evaluate(
                    "document.documentElement.scrollWidth>innerWidth"
                ), (
                    width,
                    tool,
                )
        assert not errors, errors
        src = tmp + "/sample.wav"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=f=440:d=4:r=48000",
                "-af",
                "volume=0:enable='between(t,1,2)'",
                src,
            ],
            check=True,
        )
        choose_tool(page, "studio")
        page.set_viewport_size(dict(width=1280, height=900))
        f = page.frame_locator("#frame-studio")

        def el(k):
            return f.locator("#" + k)

        def click(k):
            el(k).click()

        el("path").fill(src)
        click("load")
        el("wave").wait_for()
        click("play")
        page.wait_for_timeout(400)
        assert el("player").evaluate("a=>a.currentTime") > 0
        click("play")
        click("split")
        f.locator("#clips button").nth(2).wait_for()
        click("undo")
        click("redo")
        click("undo")
        el("zoom").evaluate("e=>{e.value=2;e.dispatchEvent(new Event('input'))}")
        page.wait_for_timeout(150)
        f.locator("#editor:not([disabled])").wait_for()
        el("wave").scroll_into_view_if_needed()
        box = el("wave").bounding_box()

        def drag(a, b):
            page.mouse.move(box["x"] + a * box["width"], box["y"] + 65)
            page.mouse.down()
            page.mouse.move(box["x"] + b * box["width"], box["y"] + 65, steps=8)
            page.mouse.up()

        drag(0.05, 0.15)
        drag(0.15, 0.18)
        assert abs(float(el("b").input_value()) - 0.72) < 0.02
        el("loop").check()
        click("listen")
        page.wait_for_timeout(800)
        assert el("player").evaluate("a=>!a.paused && a.currentTime<.8")
        click("play")
        el("loop").uncheck()
        click("trim")
        f.locator("#detail").get_by_text("Source timeline", exact=False).wait_for()
        click("undo")
        click("all")
        click("detect")
        el("list").locator("input").first.wait_for()
        assert not el("list").locator("input").first.is_checked()
        el("list").locator("input").first.check()
        click("apply")
        el("effect").select_option("Equaliser")
        click("add")
        f.get_by_text("↑", exact=True).click()
        assert f.locator(".fx strong").first.inner_text() == "Equaliser"
        f.get_by_text("Disable", exact=True).first.click()
        page.once("dialog", lambda d: d.accept("studio test"))
        click("save")
        click("wet")
        f.locator("#wet.active").wait_for()
        click("dry")
        page.on("dialog", lambda d: d.accept())
        click("export")
        page.wait_for_selector('#history strong:has-text("completed")')
        assert not errors, errors
        print("Studio passed")
    finally:
        p.terminate()
        p.wait()
