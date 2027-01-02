"""Check the static site with Python's standard library."""
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1] / "public"
ORIGIN = "https://yurufuwasystem.dev"
ISSUES = "https://github.com/caprice1026-disc/YurufuwaSystem/issues"
CONTACT = "https://forms.gle/2CBCPpTao1Q57B6EA"
PAGES = {"/": "ゆるふわシステム", "/services/": "サービス案内", "/terms/": "利用規約", "/privacy/": "プライバシーポリシー"}
ASSETS = {"/site.css", "/favicon.svg"}
CRAWLER_FILES = {"sitemap.xml", "robots.txt"}
NAVIGATION = ["/services/", "/services/#account", "/services/#contact"]
# Keep these as standalone links so their full tap area stays active on narrow screens.
SECTION_ACTIONS = {
    "/terms/": {"withdrawal": {"/privacy/#controls"}},
    "/services/": {"withdrawal": {"/privacy/#device-data", "/privacy/#controls", CONTACT}},
    "/privacy/": {"controls": {"#unlink-device", "/services/#wikimf-withdrawal", "/services/#account-withdrawal"}},
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Document(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.stack = []
        self.ids = set()
        self.links = []
        self.header = []
        self.menu = []
        self.contact_label = ""
        self.sections = []
        self.contact_links = set()
        self.section_actions = {}
        self.stylesheets = []
        self.footer = set()
        self.tags = []
        self.canonical = None
        self.heading = ""

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        self.tags.append(tag)
        check(tag not in {"script", "iframe", "base", "object", "embed", "form"}, tag)
        check(not any(a.startswith("on") for a in attr), attrs)
        if "id" in attr:
            check(attr["id"] not in self.ids, f"duplicate id: {attr['id']}")
            self.ids.add(attr["id"])
        if tag == "html":
            check(attr.get("lang") == "ja", "language")
        if tag == "img":
            check("alt" in attr, "missing alt")
        if tag == "link":
            if attr.get("rel") == "canonical":
                self.canonical = attr["href"]
            if attr.get("rel") == "stylesheet":
                self.stylesheets.append(attr["href"])
        if tag == "h3" and "id" in attr:
            check(attr.get("tabindex") == "-1", f"{self.path}#{attr['id']}: focus target")
        if tag == "section":
            section_id = attr.get("id")
            check(section_id and attr.get("tabindex") == "-1", f"{self.path}#{section_id}: focus target")
            self.sections.append(section_id)
        if tag == "a":
            self.record_anchor(attr["href"])
        if tag in {"img", "link", "a"}:
            self.links.append(attr["src" if tag == "img" else "href"])
        if tag not in {"img", "meta", "br", "link", "hr", "wbr"}:
            self.stack.append(tag)

    def record_anchor(self, href):
        if "header" in self.stack:
            self.header.append(href)
            if "nav" in self.stack:
                self.menu.append(href)
        if "footer" in self.stack:
            self.footer.add(href)
        if "contact" in self.sections:
            self.contact_links.add(href)
        if self.sections and self.stack[-1] == "section":
            self.section_actions.setdefault(self.sections[-1], set()).add(href)

    def handle_endtag(self, tag):
        check(self.stack and self.stack.pop() == tag, f"{self.path}: unexpected </{tag}>")
        if tag == "section":
            self.sections.pop()

    def handle_data(self, data):
        if "h1" in self.stack:
            self.heading += data
        if "header" in self.stack and "a" in self.stack and self.header[-1] == "/services/#contact":
            self.contact_label += data

    def validate(self, title):
        path = self.path
        check(not self.stack and self.heading == title, f"{path}: heading or unclosed tag")
        check(self.canonical == ORIGIN + path, f"{path}: canonical")
        for tag in ("title", "h1", "header", "main", "footer"):
            check(self.tags.count(tag) == 1, f"{path}: {tag}")
        check(self.header == ["/", *NAVIGATION] and self.menu == NAVIGATION, f"{path}: header navigation")
        check(self.contact_label.strip() == "お問い合わせ", f"{path}: contact label")
        check({"/privacy/", "/terms/"} <= self.footer, f"{path}: footer")
        if path != "/":
            check(CONTACT in self.contact_links, f"{path}#contact: missing Google Form")
            check(ISSUES in self.contact_links, f"{path}#contact: missing GitHub Issues")
        for section, required in SECTION_ACTIONS.get(path, {}).items():
            missing = required - self.section_actions.get(section, set())
            check(not missing, f"{path}#{section}: missing standalone links: {sorted(missing)}")
        check(ASSETS <= {urlsplit(link).path for link in self.links}, f"{path}: assets")
        check(len(self.stylesheets) == 1 and re.fullmatch(r"/site\.css\?v=[1-9][0-9]*", self.stylesheets[0]),
              f"{path}: expected one versioned stylesheet")


def check_sitemap():
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    check(robots == f"Sitemap: {ORIGIN}/sitemap.xml\n", "robots.txt: expected only the sitemap declaration")
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    root = ElementTree.parse(ROOT / "sitemap.xml").getroot()
    check(root.tag == ns + "urlset" and not root.attrib, "sitemap: expected urlset")
    urls = []
    for entry in root:
        check(entry.tag == ns + "url" and not entry.attrib and len(entry) == 1, "sitemap: expected url")
        loc = entry[0]
        check(loc.tag == ns + "loc" and not loc.attrib and len(loc) == 0 and loc.text, "sitemap: expected loc")
        urls.append(loc.text)
    check(sorted(urls) == sorted(ORIGIN + path for path in PAGES), "sitemap: list each canonical page once")


def main():
    files = {key.lstrip("/") + "index.html" for key in PAGES} | {a[1:] for a in ASSETS} | CRAWLER_FILES
    entries = list(ROOT.rglob("*"))
    check(not ROOT.is_symlink() and not any(p.is_symlink() for p in entries), "symlink")
    check({p.relative_to(ROOT).as_posix() for p in entries if p.is_file()} == files, "public files")
    for file in files:
        data = (ROOT / file).read_bytes()
        check(0 < len(data) <= 262144 and "\ufffd" not in data.decode(), file)
    check_sitemap()
    icon = ElementTree.parse(ROOT / "favicon.svg")
    for el in icon.iter():
        check(el.tag.rsplit("}", 1)[-1] in {"svg", "path", "circle"}, el.tag)
        check(not any(k.startswith("on") or k.endswith("href") for k in el.attrib), el.tag)
    docs = {}
    for path, title in PAGES.items():
        doc = docs[path] = Document(path)
        doc.feed((ROOT / path[1:] / "index.html").read_text(encoding="utf-8"))
        doc.close()
        doc.validate(title)

    stylesheets = {doc.stylesheets[0] for doc in docs.values()}
    check(len(stylesheets) == 1, f"inconsistent CSS versions: {sorted(stylesheets)}")

    for path, doc in docs.items():
        for link in doc.links:
            dest = urlsplit(urljoin(ORIGIN + path, link))
            check(dest.scheme == "https" and dest.hostname, link)
            if dest.netloc == urlsplit(ORIGIN).netloc:
                check(dest.path in docs or dest.path in ASSETS, link)
                if dest.fragment:
                    check(dest.fragment in docs[dest.path].ids, f"{path}: {link}")
    checker = "https://checker.yurufuwasystem.dev/"
    check(all(checker in docs[path].links for path in ("/", "/services/")), "missing checker link")
    check("/privacy/#checker" in docs["/services/"].links, "missing checker privacy notice")
    check("/services/#checker" in docs["/terms/"].links, "missing checker scope")
    print(f"OK: {len(docs)} pages, {len(ASSETS)} assets, sitemap, robots.txt, navigation, contacts, CSS and internal links")


if __name__ == "__main__":
    main()
