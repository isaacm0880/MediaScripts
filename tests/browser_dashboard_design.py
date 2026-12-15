"""Real-server search, responsive layouts, module preferences and shared themes."""
import os
from pathlib import Path
import subprocess as sp
import tempfile
from playwright.sync_api import sync_playwright, expect
from browser_helpers import choose_tool

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    proc = sp.Popen(['bash', os.getenv('MEDIA_TEST_DASHBOARD', 'bin/media-tools-web')],
                    stdout=sp.PIPE, stderr=sp.PIPE,
                    env=dict(os.environ, BROWSER='true', XDG_CONFIG_HOME=tmp,
                             XDG_STATE_HOME=tmp, HOME=tmp))
    try:
        url = proc.stdout.readline().decode().split()[0]
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=1440, height=1000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator('.clip').first).to_be_visible()
        page.wait_for_function('document.querySelector(".clip").hasAttribute("data-available")')
        registry = page.request.get(url + '/registry.json').json()
        tools = [m for m in registry['modules'] if m['navigation'] and m.get('web_enabled', True)]
        assert page.locator('.clip').count() == len(tools)
        for legacy in ['resolve', 'png', 'square', 'keyboard']:
            assert not page.locator('.clip[href="#' + legacy + '"]').count()
        page.keyboard.press('/')
        expect(page.locator('#toolFilter')).to_be_focused()
        page.locator('#toolFilter').fill('workbench')
        expect(page.locator('.clip:visible')).to_have_count(1)
        page.keyboard.press('Enter')
        expect(page.locator('#frame-video')).to_be_visible()
        expect(page.locator('[data-route="video"]').first).to_have_attribute('aria-current', 'page')
        choose_tool(page, 'home')
        page.locator('#toolFilter').fill('no matching tool 123')
        expect(page.locator('#noMatch')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('.clip:visible')).to_have_count(len(tools))
        choose_tool(page, 'settings')
        page.locator('#module-image').uncheck()
        expect(page.locator('#moduleStatus')).to_contain_text('saved')
        choose_tool(page, 'home')
        expect(page.locator('.clip[href="#image"]')).to_have_count(0)
        page.reload()
        page.goto(url + '/#image')
        expect(page.locator('#disabledTool')).to_be_visible()
        page.locator('#disabledTool a').click()
        page.locator('#module-image').check()
        expect(page.locator('#moduleStatus')).to_contain_text('saved')
        choose_tool(page, 'home')
        expect(page.locator('.clip[href="#image"]')).to_be_visible()
        for width in [1440, 1100, 860, 859, 800, 390, 320]:
            page.set_viewport_size(dict(width=width, height=1000))
            choose_tool(page, 'home')
            assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
            for tool in ['image', 'background', 'cover', 'audio', 'presence', 'settings', 'queue']:
                choose_tool(page, tool)
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), (width, tool)
            for tool in ['video', 'scenepack', 'music', 'studio', 'ai', 'downloader', 'convert', 'crop']:
                choose_tool(page, tool)
                frame = page.frame_locator('#frame-' + tool)
                frame.locator('body').wait_for()
                frame.locator('link[href="/ui-theme.css"]').wait_for(state='attached')
                expect(frame.locator('body')).to_have_css('background-color', 'rgb(26, 27, 30)')
                assert not frame.locator('html').evaluate('el=>el.scrollWidth > innerWidth'), (width, tool, 'iframe overflow')
        page.set_viewport_size(dict(width=1440, height=1000))
        choose_tool(page, 'home')
        shots = os.getenv('MEDIA_DESIGN_SCREENSHOTS')
        if shots:
            folder=Path(shots);folder.mkdir(parents=True, exist_ok=True)
            page.evaluate('window.scrollTo(0, 0)')
            page.screenshot(path=str(folder/'dashboard-desktop.png'), full_page=True)
            choose_tool(page, 'video')
            page.screenshot(path=str(folder/'video-workbench.png'), full_page=True)
            page.set_viewport_size(dict(width=390, height=844))
            choose_tool(page, 'home')
            page.evaluate('window.scrollTo(0, 0)')
            page.screenshot(path=str(folder/'dashboard-mobile.png'), full_page=True)
        assert not errors, errors
        browser.close()
        print('Dashboard design checks passed against actual server at seven widths.')
    finally:
        proc.terminate()
        proc.wait(timeout=10)
