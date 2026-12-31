"""Offline checks for site navigation, withdrawal actions and keyboard focus."""
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import sync_playwright

ORIGIN = "http://site.test"
PUBLIC = Path(__file__).resolve().parents[1] / "public"
PAGES = ("/", "/services/", "/terms/", "/privacy/")
FILES = {url: (url.lstrip("/") + "index.html", "text/html; charset=utf-8") for url in PAGES}
FILES["/site.css"] = ("site.css", "text/css")
FILES["/favicon.svg"] = ("favicon.svg", "image/svg+xml")

IN_VIEW = """(el, verticalTolerance = 0) => {
    const r = el.getBoundingClientRect();
    return r.top >= -verticalTolerance && r.bottom <= innerHeight + verticalTolerance
        && r.left >= 0 && r.right <= innerWidth;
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


def check_record_guidance(page, path, section):
    assert "停止" in page.locator(f'.contents a[href="{section}"]').inner_text()
    guide = page.locator(section).inner_text()
    for label in ("設定を保存", "端末ごと", "本人確認", "確定", "履歴をすべて削除", "アカウントを削除",
                  "未送信", "自動送信", "端末内の履歴", "ダウンロードした JSON", "ログイン情報",
                  "サーバー側の端末認証", "Account & devices", "「Account」", "連携端末"):
        assert label in guide, (path, label)

    assert guide.index("停止前に同期") < guide.index("全端末からのクラウド記録") < guide.index("再開前")

    # Explain local cleanup before either action can make those records inaccessible.
    warning = guide.index("連携解除やアカウント削除の前に")
    first_action = min(guide.index("「端末を解除」"), guide.index("「アカウントを削除」"))
    assert warning < first_action, path

    logout = page.locator("#account").inner_text() if path == "/services/" else guide
    assert "共通アカウントの設定からもログアウト" in logout
    if path == "/services/":
        before_unlink = guide[:guide.index("で連携を解除すると")]
        for label in ("端末番号", "解除前に Web の「連携端末」と照合", "解除後は手元で番号を確認できません",
                      "番号のない旧版", "最終送信"):
            assert label in before_unlink, label
        assert "解除を確定しない" in guide
    if path == "/privacy/":
        assert "ログアウトや連携解除で早めに無効" not in page.locator("#retention").inner_text()
        assert "このブラウザ" in guide and "端末認証は失効しません" in guide
        assert "停止・消去の前に同期" in page.locator("#device-data + p").inner_text()
        check_local_records(guide[warning:first_action])
        check_unlink_order(guide[guide.index("端末の連携を解除する"):])
        profile = page.locator("#profile").inner_text()
        for label in ("記事一覧や記事ごとの履歴", "称号を公開", "達成条件", "読書時間や記事数の下限"):
            assert label in profile, label


def check_local_records(cleanup):
    assert "保存済みの未送信を破棄" in cleanup
    # Returning to guest mode too early can prevent cleanup for the linked user.
    linked, guest = cleanup.split("ゲストの履歴", 1)
    history, pending = linked.split("未送信分も連携中", 1)
    for label in ("端末内の記事履歴をすべて消去", "現在の利用者", "連携中の履歴を消す場合"):
        assert label in history, label
    assert history.index("端末内の記事履歴を保存") < history.index("オフ")
    # Android's button label varies by version. The switch and scope are the same.
    assert pending.index("同じアカウントで以前に連携") < pending.index("すべて不要な場合だけ")
    assert pending.index("「クラウド読書記録に同意」をオフ") < pending.index("未送信記録の破棄")
    assert "連携せずに「Account」で消去" in guest
    assert guest.index("連携中の操作を済ませてから") < guest.index("ゲストに戻って") < guest.index("保存がオフ")


def check_unlink_order(steps):
    # The local device number disappears when the user unlinks.
    first_action = min(steps.index("端末側で連携を解除"), steps.index("「端末を解除」"))
    preparation = steps[:first_action]
    for label in ("解除する前に", "「連携端末」", "Chrome 拡張の「連携情報・表示名」",
                  "Android Reader の「Account」", "端末番号", "照合", "古い版", "同じ名前", "種類", "最終送信"):
        assert label in preparation, label
    assert preparation.index("照合") < preparation.index("解除を確定しない")
    assert steps.index("対象を特定できたときだけ") < steps.index("「解除する」")


def check_control_labels(page, section):
    labels = page.locator(f"{section} .control-label")
    expected = {"「Privacy & data」", "「設定を保存」", "「端末を解除」"}
    if section == "#controls":
        expected.update({"「連携情報・表示名」", "「端末内の記事履歴を保存」",
                         "「端末内の記事履歴をすべて消去」", "「クラウド読書記録に同意」"})
    assert expected <= set(labels.all_text_contents())
    for label in labels.element_handles():
        one_line = label.evaluate("el => el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1")
        assert one_line, label.inner_text()


def check_document_shortcuts(page, path):
    page.goto(ORIGIN + path)
    section = {"/services/": "#withdrawal", "/privacy/": "#controls"}.get(path)
    if section:
        check_record_guidance(page, path, section)
        check_control_labels(page, section)

    page.locator('.contents a[href="#contact"]').tap()
    page.wait_for_url(ORIGIN + path + "#contact")
    page.wait_for_selector("#contact:focus")
    page.locator(".copy > .back").tap()
    page.wait_for_url(ORIGIN + path + "#top")
    assert page.locator("header").evaluate(IN_VIEW)
    page.locator(".intro .back").tap()
    page.wait_for_url(ORIGIN + "/")


def activate_center(link, activate):
    link.evaluate("el => el.scrollIntoView({block: 'center'})")
    # A wrapped inline link can have a bounding box whose centre misses both lines.
    assert link.evaluate("el => el.getClientRects().length === 1"), link.inner_text()
    box = link.bounding_box()
    assert box and box["height"] >= 44, link.inner_text()
    activate(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def check_records_link(page, path, activate):
    page.goto(ORIGIN + path + "#withdrawal")
    check_layout(page)
    if path == "/services/":
        label = page.locator('#withdrawal a[href^="https://forms.gle/"]').inner_text()
        assert "個別" in label and "Google フォーム" in label and "非公開" in label

    activate_center(page.locator('#withdrawal a[href="/privacy/#controls"]'), activate)
    page.wait_for_url(ORIGIN + "/privacy/#controls")
    assert page.locator("#controls:focus h2").evaluate(IN_VIEW)


def follow_step(page, href, activate):
    destination = urljoin(page.url, href)
    link = page.locator(f'.copy a[href="{href}"]')
    if activate:
        activate_center(link, activate)
    else:
        page.keyboard.press("Tab")
        assert link.evaluate("el => el === document.activeElement"), href
        page.keyboard.press("Enter")
    page.wait_for_url(destination)
    heading = page.locator(f'h3#{urlsplit(destination).fragment}:focus')
    assert heading.evaluate(IN_VIEW), destination
    if not activate:
        assert heading.evaluate("el => getComputedStyle(el).outlineStyle === 'solid'"), destination


def check_back(page, previous, href):
    page.go_back()
    page.wait_for_url(ORIGIN + previous)
    # History navigation may show the fragment heading or restore the previous scroll position.
    fragment = urlsplit(previous).fragment
    targets = f'h3#{fragment}, section#{fragment} > h2, .copy a[href="{href}"]'
    # Chromium can restore a fractional link edge at the next whole scroll pixel.
    page.wait_for_function(
        f"selector => Array.from(document.querySelectorAll(selector)).some(el => ({IN_VIEW})(el, 1))",
        arg=targets,
    )


def check_steps(page, activate=None):
    page.goto(ORIGIN + "/services/")
    page.locator('.contents a[href="#withdrawal"]').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#withdrawal:focus")
    follow_step(page, "/privacy/#device-data", activate)
    follow_step(page, "#unlink-device", activate)
    check_back(page, "/privacy/#device-data", "#unlink-device")
    check_back(page, "/services/#withdrawal", "/privacy/#device-data")

    page.goto(ORIGIN + "/privacy/#controls")
    previous = "/services/#account"
    for step in ("/services/#wikimf-withdrawal", "/services/#account-withdrawal"):
        if not activate:
            page.locator(f'#controls a[href="{previous}"]').focus()
        follow_step(page, step, activate)
        check_back(page, "/privacy/#controls", step)
        previous = step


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
        check_steps(page)
        for activate in (page.mouse.click, page.touchscreen.tap):
            for path in ("/services/", "/terms/"):
                check_records_link(page, path, activate)
            check_steps(page, activate)
        print(f"OK: {width}px, contact, shortcuts, procedure links, Back, keyboard, mouse and touch")

    for width, height, font_size in ((320, 640, 16), (320, 640, 32), (960, 540, 16), (960, 540, 32)):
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
