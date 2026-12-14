"""Optional end-to-end checks from the repository root. Requires Playwright Chromium."""

import os, subprocess as sp, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on("pageerror",lambda e:print(e,flush=True))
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
        src=tmp+'/sample.wav'
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=f=440:d=4:r=48000','-af',"volume=0:enable='between(t,1,2)'",src],check=True)
        page.select_option('#nav','studio')
        page.set_viewport_size(dict(width=1280,height=900))
        f=page.frame_locator('#frame-studio')
        def el(k):return f.locator('#'+k)
        def click(k):el(k).click()
        el('path').fill(src);click('load')
        el('wave').wait_for()
        click('play')
        page.wait_for_timeout(400)
        assert el('player').evaluate('a=>a.currentTime')>0
        click('play')
        click('split')
        f.locator('#clips button').nth(2).wait_for()
        click('undo');click('redo');click('undo')
        click('detect')
        el('list').locator('input').first.wait_for()
        assert not el('list').locator('input').first.is_checked()
        el('list').locator('input').first.check()
        click('apply');click('wet')
        f.locator('#wet.active').wait_for()
        click('dry')
        page.on('dialog',lambda d:d.accept())
        click('export')
        page.wait_for_selector('#history strong:has-text("completed")')
        assert not errors,errors
        print("Studio passed")
    finally:
        p.terminate();p.wait()
