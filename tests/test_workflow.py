"""以临时源码验证设计冻结与任务交接。"""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from acf.design import read_design
from acf.workflow import candidate, freeze, generate, Blocked


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "score.cpp"
        self.file.write_bytes(b"original")
        self.doc = read_design(EXAMPLE)
        self.doc["sources"][0].update(path=self.file.name, sha256=hashlib.sha256(b"original").hexdigest())
        self.fn = self.doc["functions"][0]
        self.fn.update(operation="modify", permission="仅函数体", file=self.file.name,
                       review="复用原范围常量，校验失败保持原值，其他字段无变化。")

    def snapshot(self):
        return candidate(self.doc, self.root)

    def second(self):
        other = copy.deepcopy(self.fn)
        other.update(id="FUNC-02", signature="int OtherScore()", depends_on=["FUNC-01"],
                     checks=[], no_checks_reason="Return a constant.",
                     steps=[dict(id="STEP-06", action="Return 0.", next=[])])
        self.doc["functions"].insert(0, other)
        for ac in self.doc["acceptance"]:
            ac["functions"].append(other["id"])
        return other

    def test_chain_and_group(self):
        other = self.second()
        snap = self.snapshot()
        tasks = generate(snap, snap, snap["sha256"])["tasks"]
        self.assertEqual(["FUNC-01", "FUNC-02"], [t["id"] for t in tasks])
        self.assertEqual(["FUNC-01"], tasks[1]["depends_on"])
        self.assertEqual(5, len(tasks[0]["tests"]))
        other["task_id"] = self.fn["task_id"] = "TASK-01"
        self.assertEqual(2, len(self.snapshot()["plan"][0]["targets"]))

    def test_keep(self):
        self.fn["operation"] = "keep"
        snap = self.snapshot()
        bundle = generate(snap, snap, snap["sha256"])
        self.assertEqual([], bundle["tasks"])
        self.assertEqual([self.fn], bundle["read_only_functions"])

    def test_blocked(self):
        self.fn["checks"] = []
        with self.assertRaisesRegex(Blocked, "校验"):
            self.snapshot()

    def test_cycle(self):
        self.second()
        self.fn["depends_on"] = ["FUNC-02"]
        with self.assertRaisesRegex(Blocked, "循环"):
            self.snapshot()

    def test_unreviewed(self):
        del self.fn["review"]
        with self.assertRaisesRegex(Blocked, "评审"):
            self.snapshot()

    def test_test_without_acceptance(self):
        self.doc["acceptance"][1]["tests"].pop()
        with self.assertRaisesRegex(Blocked, "UT-05"):
            self.snapshot()

    def test_drift(self):
        snap = self.snapshot()
        with self.assertRaises(Blocked):
            freeze(snap, "0" * 64)
        frozen = freeze(snap, snap["sha256"])
        self.fn["algorithm"] = "改变设计"
        with self.assertRaises(Blocked):
            generate(self.snapshot(), frozen, snap["sha256"])
        self.file.write_bytes(b"changed")
        with self.assertRaisesRegex(Blocked, "基线"):
            self.snapshot()

    def test_tampering(self):
        snap = self.snapshot()
        altered = copy.deepcopy(snap)
        altered["plan"].clear()
        with self.assertRaises(Blocked):
            generate(snap, altered, snap["sha256"])

    def test_new_file_appears(self):
        self.fn.update(operation="add", file="new.cpp")
        first = self.snapshot()
        (self.root / "new.cpp").write_bytes(b"new")
        self.assertNotEqual(first["sha256"], self.snapshot()["sha256"])

    def test_escape(self):
        self.fn.update(operation="add", file="../outside.cpp")
        with self.assertRaisesRegex(Blocked, "越界"):
            self.snapshot()

    def test_cli_handoff(self):
        source = self.root / "design.json"
        source.write_text(json.dumps(self.doc), encoding="utf-8")
        frozen = self.root / "frozen.json"
        report = self.root / "review.md"
        target = self.root / "tasks.json"
        cmd = [sys.executable, "-B", "-m", "acf"]
        common = [source, "--root", self.root]
        subprocess.run([*cmd, "design", "review", *common, "-o", report], check=True)
        # 仅在临时夹具中模拟外部批准，实际调用者必须核实用户批准。
        approved = report.read_text("utf-8").split("`")[-2]
        common += ["--approved-sha256", approved]
        subprocess.run([*cmd, "design", "freeze", *common, "-o", frozen], check=True)
        generate_cmd = [*cmd, "task", "generate", *common, "--frozen", frozen]
        subprocess.run([*generate_cmd, "-o", target], check=True)
        task = read_design(target)["tasks"][0]
        self.assertEqual([self.fn], task["targets"])
        self.assertEqual(self.doc["tests"], task["tests"])
        self.doc["revision"] += 1
        source.write_text(json.dumps(self.doc), encoding="utf-8")
        stale = self.root / "stale.json"
        result = subprocess.run([*generate_cmd, "-o", stale], capture_output=True)
        self.assertEqual(1, result.returncode)
        self.assertFalse(stale.exists())
