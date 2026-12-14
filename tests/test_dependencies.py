"""验证依赖线索来源及新增判断候选。"""
import json
from pathlib import Path
import tempfile
import unittest

from acf.dependencies import compare_conditions, inspect_dependencies
from acf.workflow import Blocked


class DependencyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "source"
        self.file = self.root / "module" / "src" / "A.cpp"
        self.file.parent.mkdir(parents=True)
        self.file.write_text(
            '// #include "LineComment.h"\n/*\n#include "BlockComment.h"\n*/\n'
            '#include "Config.h"\n# include <Data/Record.h>\n',
            "utf-8-sig",
        )
        self.check = dict(id="CHECK-01", condition="!ready", owner="A", basis="调用者需比对接口",
                          effect="提前返回")
        self.fn = dict(id="FUNC-01", file="module/src/A.cpp", operation="modify",
                       sources=["SRC-01"], checks=[self.check])
        self.doc = dict(functions=[self.fn], sources=[dict(id="SRC-01", path="module/src/A.cpp",
                                                           symbol="A", reuse="复用现有接口")])

    def write_database(self, directory):
        database = self.base / "compile_commands.json"
        database.write_text(json.dumps([dict(directory=str(directory), file="A.cpp", arguments=[
            "CL.exe", "/DDEBUG", "/I", "Example SDK", "/FIconfig.h", "A.cpp",
        ])]), "utf-8")
        return database

    def test_records_evidence_and_keeps_check_ownership_unverified(self):
        (self.root / "CMakeLists.txt").write_text("add_subdirectory(module)\n", "utf-8")
        (self.root / "module" / "CMakeLists.txt").write_text(
            '# target_link_libraries(Wrong Fake)\n#[=[\nfind_package(Fake)\n]=]\n'
            'message("Contains target_link_libraries(AnotherFake)")\n'
            'target_link_libraries (\n  app PRIVATE Example::Data\n)\n',
            "utf-8",
        )
        include_log = self.base / "build.log"
        include_log.write_text(
            r'注意: 包含文件:  E:\SDK\实际 SDK\Config.h' + "\n"
            r'注意: 包含文件:   E:\SDK\Common.h' + "\n"
            '[2/2] Building CXX object\n'
            r'Note: including file:  E:\SDK\Record.h' + "\n",
            "utf-16",
        )
        report = inspect_dependencies(self.root, self.doc, self.write_database(self.file.parent), include_log)
        record = report["files"]["module/src/A.cpp"]
        self.assertIn("-DDEBUG", record["compile_flags"])
        self.assertIn(str(self.file.parent / "Example SDK"), record["compile_flags"])
        self.assertEqual([(item["line"], item["header"]) for item in record["source_includes"]],
                         [(5, "Config.h"), (6, "Data/Record.h")])
        self.assertEqual([(item["file"], item["line"], item["command"]) for item in record["cmake"]],
                         [("module/CMakeLists.txt", 6, "target_link_libraries"),
                          ("CMakeLists.txt", 1, "add_subdirectory")])
        self.assertIn("Example::Data", record["cmake"][0]["text"])
        self.assertEqual(record["functions"][0]["checks"], [self.check])
        self.assertEqual(record["functions"][0]["sources"][0]["id"], "SRC-01")
        logged = report["show_includes"]
        self.assertEqual([(item["line"], item["depth"], item["parent_line"]) for item in logged],
                         [(1, 1, None), (2, 2, 1), (4, 1, None)])
        self.assertIn("实际 SDK", logged[0]["path"])
        self.assertTrue(report["limitations"])

    def test_database_for_another_copy_does_not_supply_flags(self):
        database = self.write_database(self.base / "another-copy")
        record = inspect_dependencies(self.root, self.doc, database)["files"]["module/src/A.cpp"]
        self.assertIsNone(record["compile_flags"])
        self.assertIn("匹配 0 次", record["compile_error"])
        self.assertEqual(record["source_includes"][0]["header"], "Config.h")

    def test_rejects_out_of_root_function_path(self):
        self.fn["file"] = "../outside.cpp"
        with self.assertRaises(Blocked):
            inspect_dependencies(self.root, self.doc)

    def test_records_candidate_conditions_with_nesting_and_occurrence_counts(self):
        before = "if (IsReady (item)) {}\nwhile (running) {}\n"
        after = (
            'if (IsReady(item)) {}\n'
            'while (running) {}\n'
            'const auto text = R"(if (in_text) {})";\n'
            'const auto escaped = "abc\\\" while (in_text) {}";\n'
            '// while (in_comment) {}\n'
            '/* if (also_in_comment) {} */\n'
            '#define TEST(x) if (from_macro(x)) {}\n'
            'if (IsReady(item)) {}\n'
            'if ((item != nullptr) && IsValid(item)) {}\n'
            'for (int i = 0; i < Limit(item); ++i) {}\n'
        )
        self.assertEqual(compare_conditions(before, after), [
            dict(kind="if", condition="IsReady(item)", line=8),
            dict(kind="if", condition="(item != nullptr) && IsValid(item)", line=9),
            dict(kind="for", condition="i < Limit(item)", line=10),
        ])

    def test_condition_only_compares_the_loop_test_and_preserves_operator_tokens(self):
        before = "for (int i = 0; i < 3; ++i) {}\nif (number + +delta) {}\n"
        after = "for (int i = 1; i < 3; i++) {}\nif (number++ + delta) {}\n"
        self.assertEqual(compare_conditions(before, after),
                         [dict(kind="if", condition="number++ + delta", line=2)])
