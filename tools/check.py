"""Check the static site with Python's standard library."""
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
        if tag == "link" and attr.get("rel") == "canonical":
            self.canonical = attr["href"]
        if "footer" in self.stack and tag == "a":
            self.footer.add(attr["href"])
        if tag in {"img", "link", "a"}:
            self.links.append(attr["src" if tag == "img" else "href"])
        if tag not in {"img", "meta", "br", "link", "hr", "wbr"}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        check(self.stack and self.stack.pop() == tag, f"{self.path}: unexpected </{tag}>")

    def handle_data(self, data):
        if "h1" in self.stack:
            self.heading += data


def main():
    files = {key.lstrip("/") + "index.html" for key in PAGES} | {a[1:] for a in ASSETS}
    entries = list(ROOT.rglob("*"))
    check(not ROOT.is_symlink() and not any(p.is_symlink() for p in entries), "symlink")
    check({p.relative_to(ROOT).as_posix() for p in entries if p.is_file()} == files, "public files")
    for file in files:
        data = (ROOT / file).read_bytes()
        check(0 < len(data) <= 262144 and "\ufffd" not in data.decode(), file)
    icon = ElementTree.parse(ROOT / "favicon.svg")
    for el in icon.iter():
        check(el.tag.rsplit("}", 1)[-1] in {"svg", "path", "circle"}, el.tag)
        check(not any(k.startswith("on") or k.endswith("href") for k in el.attrib), el.tag)
    docs = {}
    for path, title in PAGES.items():
        doc = docs[path] = Document(path)
        doc.feed((ROOT / path[1:] / "index.html").read_text(encoding="utf-8"))
        doc.close()
        check(not doc.stack and doc.heading == title, f"{path}: heading or unclosed tag")
        check(doc.canonical == ORIGIN + path, f"{path}: canonical")
        for tag in ("title", "h1", "header", "main", "footer"):
            check(doc.tags.count(tag) == 1, f"{path}: {tag}")
        check({"/privacy/", "/terms/"} <= doc.footer, f"{path}: footer")
        check({ISSUES, "/", "/services/", "/services/#account"} <= set(doc.links), f"{path}: navigation")
        if path in {"/services/", "/terms/", "/privacy/"}:
            check(CONTACT in doc.links, f"{path}: contact form")
        check(ASSETS <= {urlsplit(link).path for link in doc.links}, f"{path}: assets")

    for path, doc in docs.items():
        for link in doc.links:
            dest = urlsplit(urljoin(ORIGIN + path, link))
            check(dest.scheme == "https" and dest.hostname, link)
            if dest.netloc == urlsplit(ORIGIN).netloc:
                check(dest.path in docs or dest.path in ASSETS, link)
                if dest.fragment:
                    check(dest.fragment in docs[dest.path].ids, f"{path}: {link}")
    print(f"OK: {len(docs)} pages, {len(ASSETS)} assets, all internal links and anchors")


if __name__ == "__main__":
    main()
