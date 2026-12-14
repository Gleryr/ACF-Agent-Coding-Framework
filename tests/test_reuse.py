import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from acf.design import read_design
from acf.reuse import analyze, record
from acf.workflow import Blocked


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "score" / "design.json"


class ReuseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name) / "reuse"
        self.doc = read_design(EXAMPLE)

    def library_files(self):
        return {
            path.relative_to(self.library): path.read_bytes()
            for path in self.library.rglob("*")
            if path.is_file()
        }

    def test_analyze_missing_library_is_read_only(self):
        self.assertEqual([], analyze(self.doc, self.library, "test", ["range"]))
        self.assertFalse(self.library.exists())

    def test_record_rejects_duplicate_category_at_same_revision(self):
        observed = record(self.doc, self.library, "test", ["range"], "Check bounds", "Input type")
        self.assertEqual("observed", observed["status"])
        before = self.library_files()
        self.assertTrue(before)
        with self.assertRaises(Blocked):
            record(self.doc, self.library, "test", ["other"], "Replacement", "Other input")
        self.assertEqual(before, self.library_files())
        self.assertEqual(
            "observed",
            record(self.doc, self.library, "template", ["range"], "Check bounds", "Input type")["status"],
        )

    def test_analyze_filters_history_and_returns_candidates(self):
        record(self.doc, self.library, "pattern", ["legacy", "range"], "Previous check", "Old type")
        record(
            dict(self.doc, revision=2), self.library, "pattern", ["Range", "bounds", "range"],
            "Check bounds", "Input type",
        )
        query = dict(self.doc, id="SCORE-02", revision=2)
        record(dict(query, revision=1), self.library, "pattern", ["range"], "Same design", "Type")
        record(dict(self.doc, id="SCORE-03"), self.library, "library", ["range"], "Other category", "Type")
        record(dict(self.doc, id="SCORE-04"), self.library, "pattern", ["storage"], "Other topic", "Type")
        before = self.library_files()
        query_before = deepcopy(query)

        matches = analyze(query, self.library, "pattern", ["RANGE", "BOUNDS", "bounds", "legacy"])

        self.assertEqual(1, len(matches))
        match = matches[0]
        self.assertEqual(self.doc["id"], match["design_id"])
        self.assertEqual("candidate", match["status"])
        self.assertEqual(["bounds", "range"], match["shared_tags"])
        self.assertEqual("Check bounds", match["common"])
        self.assertEqual("Input type", match["variation"])
        self.assertEqual([], analyze(query, self.library, "pattern", ["legacy"]))
        self.assertEqual(before, self.library_files())
        self.assertEqual(query_before, query)

    def test_pending_design_can_analyze_but_cannot_record(self):
        record(self.doc, self.library, "test", ["range"], "Check bounds", "Input type")
        query = deepcopy(self.doc)
        query["id"] = "SCORE-02"
        query["decisions"][0]["status"] = "pending"
        before = self.library_files()

        matches = analyze(query, self.library, "test", ["range"])
        self.assertEqual([self.doc["id"]], [match["design_id"] for match in matches])
        with self.assertRaises(Blocked):
            record(query, self.library, "test", ["range"], "Check bounds", "Input type")
        self.assertEqual(before, self.library_files())

    def test_rejects_unknown_category(self):
        with self.assertRaises(Blocked):
            record(self.doc, self.library, "unknown", ["range"], "Check bounds", "Input type")
        with self.assertRaises(Blocked):
            analyze(self.doc, self.library, "unknown", ["range"])
        self.assertFalse(self.library.exists())
