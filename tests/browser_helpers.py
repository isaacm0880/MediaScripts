"""Navigate through the desktop sidebar or the compact mobile selector."""


def choose_tool(page, tool):
    selector = page.locator('#nav')
    if selector.is_visible():
        selector.select_option(tool)
    else:
        page.locator('[data-route="' + tool + '"]').first.click()
    page.wait_for_function('id => typeof current !== "undefined" && current === id', arg=tool)
