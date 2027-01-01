import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("update", ROOT / "ops" / "update.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)
TAG = "site-v1.0.0"
SHA = "a" * 40


def runs(path):
    name = "release" if "release.yml" in path else "ci"
    return {"workflow_runs": [{
        "head_branch": TAG if name == "release" else "main",
        "path": f".github/workflows/{name}.yml",
        "head_sha": SHA, "event": "push", "status": "completed", "conclusion": "success",
        "repository": {"id": site.REPO_ID}, "head_repository": {"id": site.REPO_ID},
        "actor": {"id": site.OWNER_ID}, "triggering_actor": {"id": site.OWNER_ID},
        "display_title": f"Publish {TAG}",
    }]}


class ReleaseTests(unittest.TestCase):
    def test_versions(self):
        self.assertGreater(site.version("site-v1.12.0"), site.version("site-v1.9.0"))
        for value in ("v1.2.3", "site-v01.2.0", "site-v1.2.3-rc", "../site-v1.2.3", TAG + "\n"):
            with self.assertRaises(ValueError):
                site.version(value)

    def test_actions(self):
        with patch.object(site, "api", side_effect=runs):
            site.verify_runs(SHA, TAG)
        for mismatch in ({"actor": {"id": 1}}, {"triggering_actor": {"id": 2}},
                         {"head_repository": {"id": 3}}, {"head_branch": "other"},
                         {"conclusion": "failure"}, {"head_sha": "b" * 40}):
            release = runs("release.yml")
            release["workflow_runs"][0].update(mismatch)
            with patch.object(site, "api", side_effect=[runs("ci.yml"), release]):
                with self.assertRaises(ValueError):
                    site.verify_runs(SHA, TAG)
        ci = runs("ci.yml")
        ci["workflow_runs"][0]["conclusion"] = "failure"
        with patch.object(site, "api", return_value=ci):
            with self.assertRaises(ValueError):
                site.verify_runs(SHA, TAG)

    def setUp(self):
        self.files = {p: (ROOT / "public" / p).read_bytes() for p in site.FILES}
        self.tree = {"truncated": False, "tree": []}
        for name, body in self.files.items():
            blob = f"blob {len(body)}\0".encode() + body
            self.tree["tree"].append({"path": "public/" + name, "type": "blob", "mode": "100644",
                                      "size": len(body), "sha": hashlib.sha1(blob).hexdigest()})

    def bundle(self, files):
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            for path, content in files.items():
                archive.writestr(path, content)
        return data.getvalue()

    def test_contents(self):
        good = self.bundle(self.files)
        self.assertEqual(site.validate_bundle(good, self.tree), self.files)
        extra = self.bundle({**self.files, "../index.html": b"unexpected"})
        with self.assertRaises(ValueError):
            site.validate_bundle(extra, self.tree)
        self.tree["tree"][0]["sha"] = "0" * 40
        with self.assertRaises(ValueError):
            site.validate_bundle(good, self.tree)
        self.tree["tree"][0]["mode"] = "120000"
        with self.assertRaises(ValueError):
            site.validate_bundle(good, self.tree)

    def test_crawler_files_are_required(self):
        for path in ("sitemap.xml", "robots.txt"):
            files = self.files.copy()
            files.pop(path)
            with self.assertRaises(ValueError):
                site.validate_bundle(self.bundle(files), self.tree)

    def test_edge_may_only_prepend_comments_to_robots(self):
        robots = self.files["robots.txt"]
        with patch.object(site, "read_url", return_value=b"# Policy\r\n\n" + robots):
            site.probe(TAG, {"robots.txt": robots})
        for body in (b"# Missing\n", b"# " + robots, b"# Header\rDisallow: /\n" + robots,
                     b"Disallow: /\n" + robots,
                     robots + b"Allow: /\n", b"Sitemap: https://example.org/\n" + robots):
            with patch.object(site, "read_url", return_value=body), self.assertRaises(ValueError):
                site.probe(TAG, {"robots.txt": robots})
        xml = self.files["sitemap.xml"]
        with patch.object(site, "read_url", return_value=b"# Extra\n" + xml), self.assertRaises(ValueError):
            site.probe(TAG, {"sitemap.xml": xml})

    @unittest.skipIf(os.name == "nt", "Production uses POSIX symlinks")
    def test_publish_and_rollback(self):
        with tempfile.TemporaryDirectory() as base, patch.object(site, "STATE", Path(base)):
            (site.STATE / "initial").mkdir()
            site.point_to("initial")
            with patch.object(site, "probe"):
                site.activate(TAG, self.files)
            current = site.STATE / "current"
            self.assertEqual(os.readlink(current), TAG)
            with self.assertRaises(ValueError):
                site.activate("site-v0.9.0", self.files)
            with patch.object(site, "probe", side_effect=ValueError("wrong body")):
                with self.assertRaises(ValueError):
                    site.activate("site-v1.0.1", self.files)
            self.assertEqual(os.readlink(current), TAG)
            self.assertEqual((current / "index.html").read_bytes(), self.files["index.html"])
            self.assertTrue((site.STATE / "hold").exists())


if __name__ == "__main__":
    unittest.main()
