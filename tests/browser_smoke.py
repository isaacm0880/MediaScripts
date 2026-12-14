"""Optional end-to-end checks from the repository root. Requires Playwright Chromium."""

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
                "MEDIA_AI_PYTHON", str(Path.home() / ".local/share/media-tools/ai/bin/python")
            ),
        ),
    )
    try:
        url = p.stdout.readline().decode().split()[0]
        page.goto(url)
        for width in [1280, 375]:
            page.set_viewport_size(dict(width=width, height=820))
            for tool in page.locator("#nav option").evaluate_all("(opts)=>opts.map(o=>o.value)"):
                page.select_option("#nav", tool)
                page.wait_for_timeout(100)
                assert not page.evaluate("document.documentElement.scrollWidth>innerWidth"), (
                    width,
                    tool,
                )
        assert not errors, errors
        page.select_option("#nav", "audio")
        src = tmp + "/tone.wav"
        sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", src], check=True)
        page.fill("#path", src)
        page.click("#tracks")
        page.click("#listen")
        page.wait_for_selector("#sample")
        page.click("#run")
        page.wait_for_selector('#history strong:has-text("completed")')
        page.on("dialog", lambda d: d.accept("My preset"))
        page.click('#history button:has-text("Save preset")')
        page.fill("#batchPaths", src + "\n" + src)
        page.click("#batchRun")
        page.wait_for_function(
            'document.querySelectorAll("#history strong").length===3 && document.querySelectorAll("#history strong")[0].textContent.includes("completed")'
        )
        page.locator("#history select").first.select_option("audio")
        assert page.input_value("#path").endswith(".mp3")
        print("batch and handoff passed", errors)
        src = tmp + "/sample.png"
        sp.run(["magick", "-size", "350x200", "gradient:blue-white", src], check=True)
        for tool in ["image", "background"] if os.getenv("MEDIA_TEST_AI") else ["image"]:
            page.select_option("#nav", tool)
            page.fill("#path", src)
            page.click("#preview")
            page.wait_for_selector("#pair", timeout=30000)
            page.click("#run")
            page.wait_for_function(
                'document.querySelector("#history strong").textContent.includes("completed") && document.querySelectorAll("#history strong").length>='
                + str(4 if tool == "image" else 5),
                timeout=30000,
            )
            print(tool, "ok", flush=True)
        page.select_option("#nav", "settings")
        page.click("summary")
        page.click("#inspect")
        page.wait_for_selector("#report h2")
        assert "ffmpeg" in page.inner_text("#report")
        assert not errors, errors
    finally:
        p.terminate()
        p.wait()
