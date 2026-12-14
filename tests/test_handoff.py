"""验证独立验收包的摘要绑定、内容范围和输出保护。"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from acf.handoff import export_handoff
from acf.workflow import Blocked, digest


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.frozen = self.root / "approved.json"
        self.snapshot = dict(format="acf-0.2", design={"id": "DES-01", "revision": 2},
                             root=str(self.root / "source"), plan=[], baseline={})
        self.approved = digest(self.snapshot)
        self.snapshot["sha256"] = self.approved
        self.write_json(self.frozen, self.snapshot)
        self.evidence = self.root / "verification"
        self.evidence.mkdir()
        self.report = self.evidence / "evidence.json"
        self.write_json(self.report, dict(approved_sha256=self.approved, verdict="无法判定"))
        self.diff = self.root / "preview.diff"
        self.diff.write_bytes(b"--- a.cpp\r\n+++ a.cpp\r\n")
        self.output = self.root / "review"

    def write_json(self, path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def export(self):
        return export_handoff(self.frozen, self.approved, self.evidence, self.diff, self.output)

    def test_whitelist_and_hashes(self):
        expected = {"frozen.json": self.frozen, "candidate.diff": self.diff,
                    "evidence/evidence.json": self.report}
        for name in ("build.log", "ctest.log", "tests.xml", "acceptance.md"):
            path = self.evidence / name
            path.write_bytes(b"evidence\r\n")
            expected[f"evidence/{name}"] = path
        (self.evidence / "compile_commands.json").write_bytes(b"private")
        (self.evidence / "extra").mkdir()
        (self.evidence / "extra" / "build.log").write_bytes(b"unrelated")

        guide_path = self.output / "review-guide.md"
        self.assertEqual(str(guide_path), self.export())
        guide = guide_path.read_text(encoding="utf-8")
        self.assertIn("independent", guide.lower())
        self.assertIn("authorization", guide.lower())
        self.assertIn(self.approved, guide)
        expected["review-guide.md"] = guide_path
        actual = {path.relative_to(self.output).as_posix() for path in self.output.rglob("*") if path.is_file()}
        self.assertEqual(set(expected) | {"manifest.json"}, actual)
        manifest = json.loads((self.output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(self.approved, manifest["approved_sha256"])
        self.assertEqual({key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in expected.items()},
                         manifest["files"])
        for name, original in expected.items():
            self.assertEqual(original.read_bytes(), (self.output / name).read_bytes())

    def test_incomplete_verification_can_be_reviewed(self):
        self.export()
        self.assertEqual(["evidence.json"], [path.name for path in (self.output / "evidence").iterdir()])

    def test_rejects_tampered_snapshot(self):
        self.snapshot["design"]["revision"] += 1
        self.write_json(self.frozen, self.snapshot)
        with self.assertRaisesRegex(Blocked, "冻结"):
            self.export()
        self.assertFalse(self.output.exists())

    def test_rejects_mismatched_approval(self):
        self.approved = "0" * 64
        with self.assertRaisesRegex(Blocked, "冻结"):
            self.export()
        self.assertFalse(self.output.exists())

    def test_rejects_evidence_for_other_design(self):
        self.write_json(self.report, dict(approved_sha256="0" * 64))
        with self.assertRaisesRegex(Blocked, "证据"):
            self.export()
        self.assertFalse(self.output.exists())

    def test_missing_diff_creates_no_package(self):
        self.diff.unlink()
        with self.assertRaises(FileNotFoundError):
            self.export()
        self.assertFalse(self.output.exists())

    def test_output_is_never_reused(self):
        self.output.mkdir()
        existing = self.output / "review-guide.md"
        existing.write_bytes(b"previous review")
        with self.assertRaises(FileExistsError):
            self.export()
        self.assertEqual(b"previous review", existing.read_bytes())
        self.assertEqual([existing], list(self.output.iterdir()))
