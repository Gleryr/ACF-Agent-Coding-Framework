"""为独立实现和双副本验证建立同一份文件基线。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess

from .workflow import Blocked, digest


def _entry_mode(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise Blocked(f"工作区中存在重定向路径 {path}")
    return info.st_mode


def _tree(root, target=None):
    files = {}

    def visit(folder):
        for path in sorted(folder.iterdir()):
            mode = _entry_mode(path)
            if path.name.lower() == ".git":
                continue
            relative = path.relative_to(root)
            if stat.S_ISDIR(mode):
                if target is not None:
                    (target / relative).mkdir()
                visit(path)
                continue
            if not stat.S_ISREG(mode):
                raise Blocked(f"工作区中存在特殊文件 {path}")
            if target is not None:
                path = Path(shutil.copy2(path, target / relative))
            sha256 = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    sha256.update(block)
            files[relative.as_posix()] = sha256.hexdigest()

    visit(root)
    return files


def _git(root, *args):
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise Blocked("Git 操作失败 " + result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout


def _git_state(root):
    marker = root / ".git"
    if not os.path.lexists(marker):
        return None, False
    _entry_mode(marker)
    git_root = Path(os.fsdecode(_git(root, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve()
    if git_root != root:
        raise Blocked(f"Git 根目录与输入目录不一致 {git_root}")
    head = _git(root, "rev-parse", "--revs-only", "HEAD").decode("ascii").strip() or None
    # 忽略文件同样属于当前目录的实际数据，不能由干净工作树替代。
    status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching",
                  "--ignore-submodules=none")
    return head, bool(head and not status)


def create_workspace(source: Path, output: Path) -> dict:
    """从指定目录建立新运行目录，成功后返回已保存的基线记录。"""
    _entry_mode(source)
    source = source.resolve(strict=True)
    if not source.is_dir():
        raise Blocked(f"工作区源目录不存在 {source}")
    requested_output = output
    output = output.resolve()
    if source.is_relative_to(output) or output.is_relative_to(source):
        raise Blocked("工作区输出与源目录必须独立")
    if os.path.lexists(requested_output):
        raise FileExistsError(f"工作区输出已存在 {requested_output}")

    head, clean = _git_state(source)
    baseline, candidate = output / "source", output / "candidate"
    worktree = output / "worktree" if clean else None
    output.mkdir(parents=True)
    worktree_added = False
    try:
        baseline.mkdir()
        files = _tree(source, baseline)
        candidate.mkdir()
        if _tree(baseline, candidate) != files:
            raise Blocked("建立候选副本时基线发生变化")
        if worktree is not None:
            _git(source, "-c", f"core.hooksPath={output / 'no-hooks'}", "worktree", "add", "--detach",
                 str(worktree), head)
            worktree_added = True
            if _tree(worktree) != files:
                raise Blocked("Git 工作树与源目录的文件基线不一致")
        if _tree(source) != files or _git_state(source) != (head, clean):
            raise Blocked("建立工作区时源目录或 Git 基线发生变化")
        record = dict(mode="git_worktree" if clean else "snapshot", original=str(source),
                      source=str(baseline), candidate=str(candidate), worktree=str(worktree) if clean else None,
                      git_head=head, files=files)
        record["sha256"] = digest(record)
        (output / "workspace.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")
        return record
    except (OSError, ValueError, Blocked, KeyboardInterrupt):
        if worktree_added:
            _git(source, "worktree", "remove", "--force", str(worktree))
        shutil.rmtree(output)
        raise
