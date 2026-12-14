import unittest
from pathlib import Path

from acf.design import problems, read_design
from acf.render import render
from acf.verify import assess


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


class SdkTests(unittest.TestCase):
    def setUp(self):
        self.doc = read_design(EXAMPLE)
        self.doc["sdks"] = [dict(id="SDK-01", name="测试依赖", availability="headers_only",
                                 boundary="沿用现有接口", local_validation="编译调用方",
                                 intranet="验证实际 SDK", deferred=["AC-01"])]

    def test_deferred(self):
        self.assertFalse(list(problems(self.doc)))
        self.assertIn("测试依赖", render(self.doc))
        for t in self.doc["tests"]:
            t["ctest"] = "local"
        self.assertEqual({"AC-01": "未验证", "AC-02": "通过"}, assess(self.doc, {"local": "通过"}))
        self.assertEqual("失败", assess(self.doc, {"local": "失败"})["AC-01"])

    def test_unknown_acceptance(self):
        self.doc["sdks"][0]["deferred"] = ["AC-999"]
        self.assertTrue(any("AC-999" in s for s in problems(self.doc)))
