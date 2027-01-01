"""Pull a verified static release. Install this program separately from the site."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.request import Request, urlopen
from zipfile import ZipFile

REPO = "caprice1026-disc/YurufuwaSystem"
REPO_ID = 1519536887
OWNER_ID = 108645246
ORIGIN = "https://yurufuwasystem.dev"
STATE = Path("/var/lib/yurufuwa-site")
FILES = ("index.html", "services/index.html", "terms/index.html", "privacy/index.html",
         "site.css", "favicon.svg", "sitemap.xml", "robots.txt")
VERSION = r"(0|[1-9][0-9]{0,5})"
MAX_FILE = 256 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def version(tag):
    if tag == "initial":
        return (-1, -1, -1)
    match = re.fullmatch(r"site-v" + r"\.".join([VERSION] * 3), tag)
    require(match, "bad version")
    return tuple(map(int, match.groups()))


def read_url(url, limit):
    req = Request(url, headers={"User-Agent": "YurufuwaSystem-Site/1", "Accept-Encoding": "identity"})
    with urlopen(req, timeout=18) as resp:
        require(resp.status == 200 and resp.url.startswith("https://"), "unexpected response")
        content = resp.read(limit + 1)
    require(0 < len(content) <= limit, "unexpected response size")
    return content


def api(path):
    return json.loads(read_url(f"https://api.github.com/repos/{REPO}/{path}", 2_000_000))


def verify_runs(sha, tag):
    for workflow, branch in [("ci", "main"), ("release", tag)]:
        path = f"actions/workflows/{workflow}.yml/runs?event=push&head_sha={sha}&per_page=20"
        runs = api(path)["workflow_runs"]
        matches = [run for run in runs if run["head_branch"] == branch]
        require(matches, f"missing {workflow} run")
        run = matches[0]
        require(run["repository"]["id"] == run["head_repository"]["id"] == REPO_ID
                and run["event"] == "push" and run["head_sha"] == sha
                and run["path"] == f".github/workflows/{workflow}.yml"
                and run["status"] == "completed" and run["conclusion"] == "success",
                f"{workflow} is not verified")
        if workflow == "release":
            require(run["actor"]["id"] == run["triggering_actor"]["id"] == OWNER_ID
                    and run["display_title"] == f"Publish {tag}", "release owner or tag mismatch")


def validate_bundle(data, tree):
    """Read known paths in memory. Never extract archive paths or run downloaded code."""
    require(not tree["truncated"], "incomplete tree")
    blobs = {item["path"][7:]: item for item in tree["tree"]
             if item["path"].startswith("public/") and item["type"] != "tree"}
    require(set(blobs) == set(FILES), "unexpected public files")
    content = {}
    with ZipFile(io.BytesIO(data)) as archive:
        names = [info.filename for info in archive.infolist() if not info.is_dir()]
        require(sorted(names) == sorted(FILES), "unexpected archive contents")
        for name in FILES:
            blob = blobs[name]
            entry = archive.getinfo(name)
            require(blob["mode"] == "100644" and blob["type"] == "blob"
                    and entry.file_size == blob["size"] and 0 < entry.file_size <= MAX_FILE,
                    "unexpected file type or size")
            body = archive.read(entry)
            header = f"blob {len(body)}\0".encode()
            require(hashlib.sha1(header + body).hexdigest() == blob["sha"], "Git blob mismatch")
            content[name] = body
    return content


def fetch(release):
    tag = release["tag_name"]
    version(tag)
    require(tag != "initial" and not release["draft"] and not release["prerelease"], "not stable")
    sha = api(f"commits/refs/tags/{tag}")["sha"]
    require(re.fullmatch("[0-9a-f]{40}", sha), "bad commit")
    verify_runs(sha, tag)
    tree = api(f"git/trees/{sha}?recursive=1")
    asset, = [a for a in release["assets"] if a["name"] == f"{tag}.zip"]
    require(0 < asset["size"] <= 2_000_000 and asset["state"] == "uploaded", "bad zip asset")
    body = read_url(f"https://github.com/{REPO}/releases/download/{tag}/{tag}.zip", asset["size"])
    require("sha256:" + hashlib.sha256(body).hexdigest() == asset["digest"], "release digest")
    content = validate_bundle(body, tree)
    latest = api("releases/latest")
    require((tag, release["id"]) == (latest["tag_name"], latest["id"])
            and api(f"commits/refs/tags/{tag}")["sha"] == sha, "release changed during download")
    print(f"Verified {tag} at {sha}", flush=True)
    return content


def probe(tag, files):
    for name, body in files.items():
        path = name.removesuffix("index.html")
        actual = read_url(f"{ORIGIN}/{path}?verify={tag}", MAX_FILE)
        # Cloudflare may prepend policy comments. Never ignore extra directives.
        if name == "robots.txt" and actual.endswith(body):
            prefix = actual.removesuffix(body)
            if prefix.endswith(b"\n") and all(not line.strip() or line.startswith(b"#") for line in prefix.splitlines()):
                continue
        require(actual == body, f"published file mismatch: {name}")


def point_to(tag):
    temporary = STATE / ".next"
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(tag, target_is_directory=True)
    temporary.replace(STATE / "current")


def activate(tag, files):
    previous = os.readlink(STATE / "current")
    require(version(tag) > version(previous), "refusing to replace or downgrade")
    require(set(files) == set(FILES), "incomplete site")
    dest = STATE / tag
    require(not dest.exists() and not dest.is_symlink(), "version already staged")
    with tempfile.TemporaryDirectory(dir=STATE) as work:
        public = Path(work) / "public"
        for name in FILES:
            file = public / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(files[name])
        public.rename(dest)
    point_to(tag)
    try:
        probe(tag, files)
    except Exception:
        point_to(previous)
        (STATE / "hold").write_text(f"Check {tag} before resuming. Restored {previous}.\n")
        raise
    print(f"Installed {tag}, previous version: {previous}", flush=True)


def main():
    if (STATE / "hold").exists():
        print("Updates paused")
        return
    release = api("releases/latest")
    tag = release["tag_name"]
    current = os.readlink(STATE / "current")
    if version(tag) > version(current):
        activate(tag, fetch(release))


if __name__ == "__main__":
    main()
