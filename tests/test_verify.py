"""验证编译参数提取、范围核对和 CTest 证据归属。"""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from acf.verify import assess, compare, compile_flags, results, verify
from acf.workflow import Blocked


class VerificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.db = self.base / "compile_commands.json"
        self.source = self.base / "A.cpp"
        self.entry = dict(directory=str(self.base), file="A.cpp",
                          arguments=["cl.exe", "/DDEBUG", "/I", "Example SDK", "/FIconfig.h", "/FoA.obj", "A.cpp"])
        self.doc = {"tests": [{"id": "UT-01", "ctest": "demo"}],
                    "acceptance": [{"id": "AC-01", "mandatory": True, "tests": ["UT-01"]}]}

    def test_flags(self):
        self.db.write_text(json.dumps([self.entry]))
        flags = compile_flags(self.db, self.source)
        self.assertIn("-DDEBUG", flags)
        self.assertIn(str(self.base / "Example SDK"), flags)
        self.assertIn(str(self.base / "config.h"), flags)
        self.assertNotIn("/FoA.obj", flags)

    def test_ambiguous(self):
        self.db.write_text(json.dumps([self.entry] * 2))
        with self.assertRaises(Blocked):
            compile_flags(self.db, self.source)

    def test_unapproved_difference(self):
        mirror = self.base / "mirror"
        mirror.mkdir()
        other = self.base / "base"
        other.mkdir()
        (mirror / "extra").write_text("unexpected")
        with self.assertRaises(Blocked):
            compare(other, mirror, {})

    def test_test_status(self):
        path = self.base / "test.xml"
        for tag, expected in [("", "通过"), ("<failure/>", "失败"), ("<skipped/>", "未验证")]:
            path.write_text('<testsuite><testcase name="demo">' + tag + '</testcase></testsuite>')
            self.assertEqual(expected, assess(self.doc, results(path))["AC-01"])

    def test_evidence_gaps(self):
        self.assertEqual("未验证", assess(self.doc, {})["AC-01"])
        self.doc["acceptance"][0]["tests"] = []
        self.assertEqual("未验证", assess(self.doc, {"demo": "通过"})["AC-01"])

    def test_verification_failure(self):
        root, mirror = self.base / "original", self.base / "copy"
        for folder in (root, mirror):
            folder.mkdir()
            (folder / "A.cpp").write_bytes(b"original")
        self.entry["directory"] = str(mirror)
        self.db.write_text(json.dumps([self.entry]))
        self.doc["functions"] = [{"file": "A.cpp"}]
        self.doc["title"] = "临时测试"
        self.doc["acceptance"][0]["expected"] = "必须有真实用例"
        for code, verdict in [(1, "不通过"), (0, "无法判定")]:
            out = self.base / str(code)
            args = SimpleNamespace(root=root, copy=mirror, build_dir=self.base,
                                   evidence=out, approved_sha256="fixture")
            with patch("acf.verify.subprocess.run", return_value=SimpleNamespace(returncode=code)) as run:
                with self.assertRaisesRegex(Blocked, verdict):
                    verify(self.doc, args, {})
                self.assertEqual(1 if code else 2, run.call_count)
            self.assertEqual(verdict, json.loads((out / "evidence.json").read_text("utf-8"))["verdict"])
