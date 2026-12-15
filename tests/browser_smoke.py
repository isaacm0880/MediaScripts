"""Optional end-to-end checks from the repository root. Requires Playwright Chromium."""

import os, subprocess as sp, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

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
        registry = page.request.get(url + '/registry.json').json()
        expected = [m for c in registry['categories'] for m in registry['modules']
                    if m['navigation'] and m['category'] == c['id']]
        assert page.locator('a.card').evaluate_all('(cards)=>cards.map(c=>c.hash.slice(1))') == [m['id'] for m in expected]
        assert page.locator('a.card strong').all_text_contents() == [m['name'] for m in expected]
        selectors = [m for m in registry['modules'] if m.get('selector')]
        assert page.locator('#nav option').evaluate_all('(opts)=>opts.map(o=>o.value)') == ['home'] + [m['id'] for m in expected + selectors]
        page.wait_for_function('document.querySelector("a.card").hasAttribute("data-available")')
        for old, target in [('png', 'image'), ('square', 'cover'), ('keyboard', 'presence'), ('resolve', 'convert')]:
            page.goto(url + '/#' + old)
            page.wait_for_function('(id)=>document.querySelector("#nav").value===id', arg=target)
            if old == 'resolve':
                page.frame_locator('#frame-convert').locator('#preset').wait_for()
                expect(page.frame_locator('#frame-convert').locator('#preset')).to_have_value('resolve')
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
        # Phase 8B: real installed module settings, using the disposable jobs above.
        def api(data):
            response=page.request.post(url+'/settings/api',data=data,headers={'Origin':url})
            assert response.ok
            return response.json()
        saved_preferences=api(dict(action='preferences'))
        before=page.request.post(url+'/queue/api',data=dict(action='list'),headers={'Origin':url}).json()
        page.goto(url+'/#settings/modules')
        expect(page.locator('#module-queue')).to_be_checked()
        expect(page.locator('#module-queue')).to_be_disabled()
        expect(page.locator('#module-settings')).to_be_disabled()
        changed=['image','music','crop','resolve','ai','studio']
        for tool in changed:
            page.uncheck('#module-'+tool)
            expect(page.locator('#module-state-'+tool)).to_contain_text('Disabled for web')
        page.reload()
        expect(page.locator('#module-image')).not_to_be_checked()
        expect(page.locator('#module-png')).to_be_checked()
        expect(page.locator('#module-state-png')).to_contain_text('Blocked by disabled')
        for tool in ('image','music','crop','ai','studio'):
            assert not page.locator('#nav option[value="'+tool+'"]').count()
            assert not page.locator('a.card[href="#'+tool+'"]').count()
        page.select_option('#nav','queue')
        for target in page.locator('select[aria-label="Send to tool"]').all():
            for tool in changed:
                assert not target.locator('option[value="'+tool+'"]').count()
        after=page.request.post(url+'/queue/api',data=dict(action='list'),headers={'Origin':url}).json()
        assert before==after
        page.select_option('#nav','video')
        expect(page.frame_locator('#frame-video').locator('#framecut')).to_be_hidden()
        expect(page.frame_locator('#frame-video').locator('#resolve')).to_be_hidden()
        direct=page.request.get(url+'/image/')
        assert direct.status==403 and '/#settings/modules' in direct.text()
        denied=page.request.post(url+'/image/api',data=dict(action='enqueue',path=src),headers={'Origin':url})
        assert denied.status==403 and denied.json()['code']=='module_disabled'
        for width in (1280,375):
            page.set_viewport_size(dict(width=width,height=820))
            page.goto(url+'/#png')
            expect(page.locator('#disabledTool')).to_be_visible()
            expect(page.locator('#disabledReason')).to_contain_text('disabled')
            page.locator('#disabledTool a').click()
            expect(page.locator('#moduleRows')).to_be_visible()
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
        # Distinguish preference status from the separate prerequisite status.
        state=page.locator('#module-image').locator('..').locator('..')
        expect(state).to_contain_text('Dependencies:')
        for tool in changed:
            page.check('#module-'+tool)
            expect(page.locator('#module-state-'+tool)).to_contain_text('Enabled for web')
        page.reload()
        expect(page.locator('#module-image')).to_be_checked()
        expect(page.locator('#nav option[value="image"]')).to_have_count(1)
        page.select_option('#nav','video')
        expect(page.frame_locator('#frame-video').locator('#framecut')).to_be_visible()
        expect(page.frame_locator('#frame-video').locator('#resolve')).to_be_visible()
        assert saved_preferences==api(dict(action='preferences'))
        assert not errors,errors
        print('module persistence, navigation/handoffs, disabled links/API, core services and re-enable passed',flush=True)
    finally:
        p.terminate()
        p.wait()
