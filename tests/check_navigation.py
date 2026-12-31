"""Offline checks for site navigation, withdrawal actions and keyboard focus."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ORIGIN = "http://site.test"
PUBLIC = Path(__file__).resolve().parents[1] / "public"
PAGES = ("/", "/services/", "/terms/", "/privacy/")
FILES = {url: (url.lstrip("/") + "index.html", "text/html; charset=utf-8") for url in PAGES}
FILES["/site.css"] = ("site.css", "text/css")
FILES["/favicon.svg"] = ("favicon.svg", "image/svg+xml")

IN_VIEW = """el => {
    const r = el.getBoundingClientRect();
    return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
}"""


def serve_local(route):
    url = urlsplit(route.request.url)
    if url.netloc != "site.test" or url.path not in FILES:
        route.abort()
        return
    filename, mime = FILES[url.path]
    route.fulfill(content_type=mime, body=(PUBLIC / filename).read_bytes())


def check_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    targets = ".action-link"
    if page.viewport_size["width"] <= 820 or page.evaluate("matchMedia('(any-pointer: coarse)').matches"):
        targets += ", .back, .contents a"
    for link in page.locator(targets).element_handles():
        rect = link.bounding_box()
        assert rect and rect["height"] >= 44, link.inner_text()
        assert rect["x"] >= 0 and rect["x"] + rect["width"] <= page.viewport_size["width"]


def check_document_shortcuts(page, path):
    page.goto(ORIGIN + path)
    section = {"/services/": "#withdrawal", "/privacy/": "#controls"}.get(path)
    if section:
        guide = page.locator(section).inner_text()
        assert "停止" in page.locator(f'.contents a[href="{section}"]').inner_text()
        for label in ("全端末からのクラウド記録", "設定を保存", "端末ごと", "本人確認", "確定",
                      "履歴をすべて削除", "アカウントを削除"):
            assert label in guide, (path, label)

    page.locator('.contents a[href="#contact"]').tap()
    page.wait_for_url(ORIGIN + path + "#contact")
    page.wait_for_selector("#contact:focus")
    page.locator(".copy > .back").tap()
    page.wait_for_url(ORIGIN + path + "#top")
    assert page.locator("header").evaluate(IN_VIEW)
    page.locator(".intro .back").tap()
    page.wait_for_url(ORIGIN + "/")


def check_withdrawal(page, path, activate):
    page.goto(ORIGIN + path + "#withdrawal")
    check_layout(page)
    if path == "/services/":
        assert page.locator("#withdrawal h3").count() >= 2
        label = page.locator('#withdrawal a[href^="https://forms.gle/"]').inner_text()
        assert "個別" in label and "Google フォーム" in label and "非公開" in label

    link = page.locator('#withdrawal a[href="/privacy/#controls"]')
    link.evaluate("el => el.scrollIntoView({block: 'center'})")
    # A wrapped inline link can have a bounding box whose centre misses both lines.
    assert link.evaluate("el => el.getClientRects().length === 1"), path
    box = link.bounding_box()
    assert box and box["height"] >= 44, path
    activate(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_url(ORIGIN + "/privacy/#controls")
    assert page.locator("#controls:focus h2").evaluate(IN_VIEW)


def check_contact_menu(page, path):
    page.goto(ORIGIN + path)
    check_layout(page)
    if path != "/":
        private = page.locator("#contact .primary-link")
        assert private.get_attribute("href").startswith("https://forms.gle/")
        assert "非公開" in private.inner_text()
        assert "（公開）" in page.locator('#contact a[href$="/issues"]').inner_text()
    page.locator('header a[href="/services/#contact"]').click()
    page.wait_for_url(ORIGIN + "/services/#contact")
    page.wait_for_selector("#contact:focus")


def check_contents(page, path, font_size):
    page.goto(ORIGIN + path)
    page.evaluate("px => document.documentElement.style.fontSize = px + 'px'", font_size)
    check_layout(page)
    index = page.locator(".contents")
    position = index.evaluate("el => getComputedStyle(el).position")
    if font_size == 32:
        assert position == "static", path
        assert page.locator(".copy").bounding_box()["width"] >= 0.8 * page.viewport_size["width"]
    elif page.viewport_size["width"] == 960 and page.evaluate("CSS.supports('container-type: inline-size')"):
        assert position == "sticky", path

    links = index.locator("a").element_handles()
    assert len(links) == page.locator(".copy section").count() > 0
    # Let Tab do all the scrolling. Focusing each link here would mask a clipped index.
    page.locator(".intro .back").focus()
    for link in links:
        page.keyboard.press("Tab")
        assert link.evaluate("el => el === document.activeElement"), (path, link.inner_text())
        assert link.evaluate(IN_VIEW), (path, font_size, link.inner_text())

    for link in links:
        check_destination(page, path, link)


def check_destination(page, path, link):
    target = link.get_attribute("href")
    link.focus()
    page.keyboard.press("Enter")
    page.wait_for_url(ORIGIN + path + target)
    assert page.locator(target + ":focus h2").evaluate(IN_VIEW), (path, target)
    page.keyboard.press("Tab")
    # Sections without links should continue to the next section or the return link.
    following = page.locator(f"{target} a, {target} ~ section a, .copy > .back").first
    assert following.evaluate("el => el === document.activeElement"), (path, target)
    assert following.evaluate(IN_VIEW), (path, target, "next link")


def check_navigation(page):
    for width in (320, 375, 1280):
        page.set_viewport_size({"width": width, "height": 640})
        for path in PAGES:
            check_contact_menu(page, path)
        for path in PAGES[1:]:
            check_document_shortcuts(page, path)
        for path in ("/services/", "/terms/"):
            for activate in (page.mouse.click, page.touchscreen.tap):
                check_withdrawal(page, path, activate)
        print(f"OK: {width}px, contact menu, document shortcuts, mouse and touch")

    for width, height, font_size in ((320, 640, 16), (960, 540, 16), (960, 540, 32)):
        page.set_viewport_size({"width": width, "height": height})
        for path in PAGES[1:]:
            check_contents(page, path, font_size)
        print(f"OK: {width}x{height}, {font_size}px text, contents and focus")


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(offline=True, has_touch=True, locale="ja-JP")
            context.route("**/*", serve_local)
            page = context.new_page()
            page.set_default_timeout(5000)
            check_navigation(page)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
