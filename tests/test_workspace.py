"""验证隔离副本和基线记录。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from acf.verify import compare
from acf.workflow import Blocked, digest
from acf.workspace import create_workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.original = base / "original"
        self.original.mkdir()
        self.output = base / "run"
        self.file = self.original / "sample.cpp"
        self.file.write_bytes(b"\xef\xbb\xbfline\r\n")

    def assert_working_copies(self, result):
        source, candidate = Path(result["source"]), Path(result["candidate"])
        files = {Path(name).as_posix(): sha for name, sha in compare(source, candidate, {}).items()}
        self.assertEqual(result["files"], files)
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), files["sample.cpp"])
        self.assertEqual(result, json.loads((self.output / "workspace.json").read_text("utf-8")))
        self.assertEqual(result["sha256"], digest({key: value for key, value in result.items() if key != "sha256"}))
        self.assertFalse((source / ".git").exists())
        self.assertFalse((candidate / ".git").exists())
        return source, candidate

    def test_offline_snapshot_preserves_files_and_empty_directories(self):
        (self.original / "empty").mkdir()
        self.original.joinpath("nested").mkdir()
        self.original.joinpath("nested", ".git").write_text("metadata", encoding="utf-8")
        self.original.joinpath("nested", "untracked.txt").write_bytes(b"untracked")
        result = create_workspace(self.original, self.output)
        source, candidate = self.assert_working_copies(result)
        self.assertEqual("snapshot", result["mode"])
        self.assertIsNone(result["git_head"])
        self.assertIsNone(result["worktree"])
        self.assertEqual(b"untracked", (candidate / "nested" / "untracked.txt").read_bytes())
        self.assertFalse((source / "nested" / ".git").exists())
        self.assertTrue((candidate / "empty").is_dir())
        (candidate / "sample.cpp").write_bytes(b"edited")
        self.assertEqual(self.file.read_bytes(), (source / "sample.cpp").read_bytes())

    @unittest.skipUnless(shutil.which("git"), "Git 不可用")
    def test_dirty_git_preserves_staged_unstaged_ignored_and_untracked_files(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.original), *args], capture_output=True, check=True).stdout

        git("init", "--quiet")
        git("add", "sample.cpp")
        self.file.write_bytes(b"current working bytes")
        (self.original / ".gitignore").write_bytes(b"ignored.tmp\n")
        (self.original / "ignored.tmp").write_bytes(b"ignored")
        (self.original / "untracked.txt").write_bytes(b"untracked")
        status = git("status", "--porcelain", "--ignored")
        index = (self.original / ".git" / "index").read_bytes()
        result = create_workspace(self.original, self.output)
        self.assert_working_copies(result)
        self.assertEqual("snapshot", result["mode"])
        self.assertIn("untracked.txt", result["files"])
        self.assertIn("ignored.tmp", result["files"])
        self.assertEqual(index, (self.original / ".git" / "index").read_bytes())
        self.assertEqual(status, git("status", "--porcelain", "--ignored"))

    def test_output_must_be_new_and_disjoint(self):
        with self.assertRaises(Blocked):
            create_workspace(self.original, self.original / "nested")
        self.assertFalse((self.original / "nested").exists())
        with self.assertRaises(Blocked):
            create_workspace(self.original, self.original.parent)
        self.output.mkdir()
        marker = self.output / "keep"
        marker.write_bytes(b"keep")
        with self.assertRaises((Blocked, FileExistsError)):
            create_workspace(self.original, self.output)
        self.assertEqual(b"keep", marker.read_bytes())

    def test_link_outside_source_is_rejected(self):
        outside = self.original.parent / "outside"
        outside.mkdir()
        (outside / "outside.txt").write_bytes(b"outside")
        link = self.original / "link"
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/j", str(link), str(outside)],
                           capture_output=True, check=True)
        else:
            link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(Blocked):
            create_workspace(self.original, self.output)
        self.assertFalse(self.output.exists())

    def test_clean_git_uses_pinned_head_for_detached_worktree(self):
        (self.original / ".git").mkdir()
        head = "a" * 40

        def execute(root, *args):
            self.assertEqual(self.original, root)
            if args == ("rev-parse", "--show-toplevel"):
                return str(self.original).encode() + b"\n"
            if args == ("rev-parse", "--revs-only", "HEAD"):
                return head.encode() + b"\n"
            if args[:1] == ("status",):
                return b""
            if "add" in args:
                self.assertEqual(("worktree", "add", "--detach", str(self.output / "worktree"), head), args[-5:])
                self.output.joinpath("worktree").mkdir()
                self.output.joinpath("worktree", ".git").write_bytes(b"metadata")
                shutil.copy2(self.file, self.output / "worktree" / self.file.name)
                return b""
            self.fail(f"意外的 Git 参数 {args}")

        with patch("acf.workspace._git", side_effect=execute):
            result = create_workspace(self.original, self.output)
        self.assert_working_copies(result)
        self.assertEqual("git_worktree", result["mode"])
        self.assertEqual(head, result["git_head"])
        self.assertTrue(Path(result["worktree"]).joinpath(".git").is_file())


if __name__ == "__main__":
    unittest.main()
