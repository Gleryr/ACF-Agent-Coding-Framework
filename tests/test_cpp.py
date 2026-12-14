"""仅对临时副本执行 C++ 写入。"""
import codecs
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from acf.cpp import prepare, apply_changes, skeleton
from acf.design import read_design
from acf.workflow import Blocked, candidate, generate


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


CLANG = os.environ.get("ACF_CLANG") or shutil.which("clang++")


@unittest.skipUnless(CLANG, "请设置 ACF_CLANG")
class CppTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "Sample.cpp"
        self.original = codecs.BOM_UTF8 + (
            '// café\r\nint Score(double x) { return 2; }\r\n'
            'int Score(int x)\r\n{ return x; }\r\nint Other() { return 8; }\r\n').encode()
        self.path.write_bytes(self.original)
        self.design = read_design(EXAMPLE)
        self.fn = self.design["functions"][0]
        self.fn.update(file="Sample.cpp", signature="int Score(int x)", operation="modify",
                       editable_scope="function_body", permission="Function body only.", review="Preserve the existing overloads.")
        self.bodies = self.root / "bodies"
        self.bodies.mkdir()
        self.body = self.bodies / "FUNC-01.cpp.body"
        self.body.write_text("    return x + 1;", encoding="utf-8")

    def bundle(self):
        self.design["sources"][0].update(path="Sample.cpp",
            sha256=hashlib.sha256(self.path.read_bytes()).hexdigest())
        snap = candidate(self.design, self.root)
        return generate(snap, snap, snap["sha256"])

    def changes(self):
        return prepare(self.bundle(), self.bodies, CLANG)

    def test_overload_crlf_and_preview(self):
        self.assertIn("int Score(int x)", skeleton(self.bundle()))
        changes = self.changes()
        self.assertEqual(self.original, self.path.read_bytes())
        apply_changes(changes)
        expected = self.original.replace(b"{ return x; }", b"{\r\n    return x + 1;\r\n}")
        self.assertEqual(expected, self.path.read_bytes())

    def test_race(self):
        changes = self.changes()
        self.path.write_bytes(b"edited")
        with self.assertRaises(Blocked):
            apply_changes(changes)
        self.assertEqual(b"edited", self.path.read_bytes())

    def test_invalid_or_escaping_body(self):
        for text in ("return unknown;", "return x; } int Extra() { return 1;",
                     "#define Other Extra\nreturn x;", " ", "return x; /*"):
            with self.subTest(text=text), self.assertRaises(Blocked):
                self.body.write_text(text, encoding="utf-8")
                self.changes()
        self.assertEqual(self.original, self.path.read_bytes())

    def test_missing_scope(self):
        del self.fn["editable_scope"]
        with self.assertRaises(Blocked):
            self.changes()

    def test_ambiguous(self):
        self.path.write_bytes(self.original + b"namespace OtherSpace { int Score(int x) {return x;} }")
        with self.assertRaises(Blocked):
            self.changes()

    def test_nonmatching_signature(self):
        self.fn["signature"] = "int Score(long x)"
        with self.assertRaises(Blocked):
            self.changes()

    def test_new_file(self):
        self.fn.update(operation="add", file="New.cpp", editable_scope="new_function")
        changes = self.changes()
        apply_changes(changes)
        self.assertEqual(codecs.BOM_UTF8 + b"int Score(int x)\n{\n    return x + 1;\n}\n",
                         (self.root / "New.cpp").read_bytes())

    def test_read_only(self):
        self.fn["operation"] = "keep"
        with self.assertRaises(Blocked):
            self.changes()

    def test_two_edits_preserve_middle(self):
        other = copy.deepcopy(self.fn)
        other.update(id="FUNC-02", signature="int Other()", checks=[], no_checks_reason="Return a constant.",
                     steps=[dict(id="STEP-06", action="Return 9.", next=[])])
        self.design["functions"].insert(0, other)
        for ac in self.design["acceptance"]:
            ac["functions"].append(other["id"])
        (self.bodies / "FUNC-02.cpp.body").write_text("    return 9;", encoding="utf-8")
        apply_changes(self.changes())
        expected = self.original.replace(b"{ return x; }", b"{\r\n    return x + 1;\r\n}")
        self.assertEqual(expected.replace(b"{ return 8; }", b"{\r\n    return 9;\r\n}"), self.path.read_bytes())

    def test_class_method(self):
        self.path.write_bytes(codecs.BOM_UTF8 + b"struct A { int Value() const; };\n"
                              b"int A::Value() const { return 2; }\n")
        self.fn["signature"] = "int A::Value() const"
        self.body.write_bytes(b"    return 3;")
        apply_changes(self.changes())
        self.assertIn(b"int A::Value() const {\n    return 3;\n}", self.path.read_bytes())

    def test_macro_body(self):
        self.path.write_bytes(codecs.BOM_UTF8 + b"#define BODY {return x;}\nint Score(int x) BODY\n")
        with self.assertRaises(Blocked):
            self.changes()

    def test_cli(self):
        self.bundle()
        design = self.root / "design.json"
        frozen = self.root / "frozen.json"
        snapshot = candidate(self.design, self.root)
        design.write_text(json.dumps(self.design), encoding="utf-8")
        frozen.write_text(json.dumps(snapshot), encoding="utf-8")
        cmd = [sys.executable, "-B", "-m", "acf", "implementation"]
        args = [design, "--root", self.root, "--frozen", frozen, "--approved-sha256", snapshot["sha256"]]
        output = subprocess.check_output([*cmd, "skeleton", *args])
        self.assertIn(b"FUNC-01.cpp.body", output)
        args.extend(["--bodies", self.bodies, "--clang", CLANG])
        diff = subprocess.check_output([*cmd, "check", *args])
        self.assertIn(b"+    return x + 1;", diff)
        self.assertEqual(self.original, self.path.read_bytes())
        self.assertEqual(diff, subprocess.check_output([*cmd, "apply", *args]))
        self.assertIn(b"return x + 1;", self.path.read_bytes())
        self.assertEqual(1, subprocess.run([*cmd, "apply", *args], capture_output=True).returncode)
