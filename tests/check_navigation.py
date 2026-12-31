"""Optional offline browser checks for the withdrawal links and the contact menu."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ORIGIN = "http://site.test"
PUBLIC = Path(__file__).resolve().parents[1] / "public"
PAGES = ("/", "/services/", "/terms/", "/privacy/")
FILES = {url: (url.lstrip("/") + "index.html", "text/html; charset=utf-8") for url in PAGES}
FILES["/site.css"] = ("site.css", "text/css")
FILES["/favicon.svg"] = ("favicon.svg", "image/svg+xml")


def serve_local(route):
    url = urlsplit(route.request.url)
    if url.netloc != "site.test" or url.path not in FILES:
        route.abort()
        return
    filename, mime = FILES[url.path]
    route.fulfill(content_type=mime, body=(PUBLIC / filename).read_bytes())


def check_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    for link in page.locator(".action-link").element_handles():
        rect = link.bounding_box()
        assert rect and rect["height"] >= 44, link.inner_text()
        assert rect["x"] >= 0 and rect["x"] + rect["width"] <= page.viewport_size["width"]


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
    assert page.locator("#controls h2").evaluate(
        "el => el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= innerHeight"
    )


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(offline=True, has_touch=True, locale="ja-JP")
            context.route("**/*", serve_local)
            page = context.new_page()
            page.set_default_timeout(5000)
            for width in (320, 375, 1280):
                page.set_viewport_size({"width": width, "height": 640})
                for path in PAGES:
                    page.goto(ORIGIN + path)
                    check_layout(page)
                    page.locator('header a[href="/services/#contact"]').click()
                    page.wait_for_url(ORIGIN + "/services/#contact")
                    page.wait_for_selector("#contact:focus")
                for path in ("/services/", "/terms/"):
                    for activate in (page.mouse.click, page.touchscreen.tap):
                        check_withdrawal(page, path, activate)
                print(f"OK: {width}px, contact menu, mouse and touch")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
