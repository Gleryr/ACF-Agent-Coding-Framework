import hashlib
import tempfile
import json
import sys
import subprocess
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from acf.design import SCHEMA, problems, read_design
from acf.render import render


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.doc = read_design(EXAMPLE)
        self.fn = self.doc["functions"][0]

    def rejects(self, text):
        self.assertIn(text, "\n".join(problems(self.doc)))

    def test_review(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual([], list(problems(self.doc)))
        self.assertEqual([], list(problems(self.doc, EXAMPLE.parent / "source")))
        report = render(self.doc)
        self.assertIn(self.doc["sources"][0]["sha256"], report)
        for label in ("STEP-01 --> STEP-03", "未检查来源文件哈希", "UT-05", "AC-02", "校验归属"):
            self.assertIn(label, report)

    def test_pending(self):
        self.doc["decisions"][0]["status"] = "pending"
        self.rejects("待确认")
        self.assertIn("暂不可编码", render(self.doc))

    def test_required_design(self):
        del self.fn["algorithm"]
        self.rejects("algorithm")

    def test_duplicate(self):
        self.fn["checks"][0]["id"] = self.fn["id"]
        self.rejects("重复编号")

    def test_flow(self):
        self.fn["steps"][0]["next"] = ["STEP-99"]
        self.rejects("不存在的步骤")
        self.rejects("不可达")

    def test_coverage(self):
        self.doc["acceptance"].pop()
        self.rejects("缺少验收条款")

    def test_binding(self):
        self.doc["tests"][0]["function_id"] = "FUNC-99"
        self.rejects("测试 UT-01 与验收函数不匹配")

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "sample.cpp"
            file.write_bytes(b"original")
            ref = self.doc["sources"][0]
            ref.update(path=file.name, sha256=hashlib.sha256(file.read_bytes()).hexdigest())
            self.assertEqual([], list(problems(self.doc, root)))
            file.write_bytes(b"modified")
            self.assertIn("基线已变化", next(problems(self.doc, root)))
            ref["path"] = "../sample.cpp"
            self.assertIn("越界", next(problems(self.doc, root)))

    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.json"
            file.write_text('{"id":1,"id":2}')
            with self.assertRaisesRegex(ValueError, "重复"):
                read_design(file)

    def test_cli_review_and_approval_boundary(self):
        self.doc["decisions"][0]["status"] = "pending"
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "design.json"
            target = Path(folder) / "design.md"
            source.write_text(json.dumps(self.doc), encoding="utf-8")
            cmd = [sys.executable, "-B", "-m", "acf", "design"]
            validate = subprocess.run([*cmd, "validate", source], capture_output=True)
            self.assertEqual(1, validate.returncode)
            render_cmd = [*cmd, "render", source, "-o", target]
            subprocess.run(render_cmd, check=True)
            self.assertIn("暂不可编码", target.read_text("utf-8"))
            target.write_bytes(b"existing")
            self.assertEqual(2, subprocess.run(render_cmd, capture_output=True).returncode)
            self.assertEqual(b"existing", target.read_bytes())
