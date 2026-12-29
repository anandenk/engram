"""Integration checks against a disposable copy of the fictional KB sample."""

import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from kb_vault import load_snapshot, write_snapshot

SAMPLE = os.environ.get("KB_SAMPLE_VAULT")
ENGINE = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 18)


@unittest.skipUnless(SAMPLE, "set KB_SAMPLE_VAULT to the fictional sample fixture")
class SnapshotTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name).resolve()
        self.vault = self.work / "sample"
        shutil.copytree(SAMPLE, self.vault, symlinks=True)
        self.out = self.work / "brain.html"

    def build(self, *options):
        return subprocess.run(
            [sys.executable, str(ENGINE / "build.py"), str(self.vault), "-o", str(self.out), *options],
            capture_output=True, text=True, check=True,
        )

    def test_build_is_private_idempotent_and_excludes_capture_text(self):
        sentinel = 'outside-memory-body-marker'
        for folder in ("raw", "inbox"):
            path = next((self.vault / folder).rglob("*.md"))
            path.write_text(path.read_text() + "\n" + sentinel, encoding="utf-8")
        args = ("--kb-vault", "--today", TODAY.isoformat())
        self.build(*args)
        first = self.out.stat()
        html = self.out.read_text(encoding="utf-8")
        config, _ = json.JSONDecoder().raw_decode(html.split("const snapshot = ", 1)[1])
        payload, _ = json.JSONDecoder().raw_decode(html.split("const payload = ", 1)[1])
        self.assertEqual(config["today"], TODAY.isoformat())
        self.assertTrue(payload["memories"])
        self.assertTrue(payload["related"])
        self.assertTrue(all("body" not in item for item in payload["related"]))
        self.assertNotIn(sentinel, html)
        self.assertNotIn(str(self.vault), html)
        self.assertNotIn("window.claude", html)
        self.assertEqual(stat.S_IMODE(first.st_mode), 0o600)
        self.build(*args)
        second = self.out.stat()
        self.assertEqual((first.st_ino, first.st_mtime_ns), (second.st_ino, second.st_mtime_ns))

    def test_same_title_and_archived_memory_preserve_distinct_ids(self):
        from kb.vault_files import read_record
        from yaml import safe_dump

        first, second = sorted((self.vault / "memory").glob("*.md"))[:2]
        a, a_body = read_record(first)
        b, b_body = read_record(second)
        a["title"] = b["title"] = "Shared fixture title"
        a["links"].append({"to": b["id"], "rel": "related"})
        archive = second.parent / "_archive"
        archive.mkdir(exist_ok=True)
        second = second.rename(archive / second.name)
        for path, fields, body in ((first, a, a_body), (second, b, b_body)):
            path.write_text("---\n" + safe_dump(fields, sort_keys=False) + "---\n" + body, encoding="utf-8")
        _, payload = load_snapshot(self.vault, TODAY)
        found = {record["id"]: record for record in payload["memories"] if record["title"] == a["title"]}
        self.assertEqual(set(found), {a["id"], b["id"]})
        self.assertFalse(found[a["id"]]["archived"])
        self.assertTrue(found[b["id"]]["archived"])
        self.assertIn(b["id"], found[a["id"]]["links"])

    def test_writes_refuse_the_vault_and_protect_existing_output_on_error(self):
        target = self.vault / "brain.html"
        with self.assertRaisesRegex(ValueError, "outside the KB vault"):
            write_snapshot(self.vault, target, "html")
        self.assertFalse(target.exists())
        self.out.write_text("previous snapshot", encoding="utf-8")
        path = next((self.vault / "memory").glob("*.md"))
        path.write_text("missing frontmatter", encoding="utf-8")
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            self.build("--kb-vault", "--today", TODAY.isoformat())
        self.assertIn("missing frontmatter", failure.exception.stderr)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "previous snapshot")

    def test_stock_mode_keeps_the_galaxy_template(self):
        self.build("--demo")
        html = self.out.read_text(encoding="utf-8")
        self.assertIn('id="viewBtn"', html)
        self.assertIn("const NOTES = {", html)
        self.assertNotIn("/* CHROME */", html)
        self.assertNotIn("const snapshot", html)


if __name__ == "__main__":
    unittest.main()
