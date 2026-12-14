"""命令行入口。"""
import argparse
import json
import os
import sys
from pathlib import Path

from .design import problems, read_design
from .cpp import apply_changes, prepare, preview, skeleton
from .render import render
from .workflow import Blocked, candidate, freeze, generate
from .verify import compare, verify


def workflow_output(args, doc):
    snapshot = candidate(doc, args.root)
    if args.command == "review":
        lines = [render(doc, True), "## 编码任务预览", "", f"目标副本　{snapshot['root']}", ""]
        for task in snapshot["plan"]:
            deps = ", ".join(task["depends_on"]) or "无"
            lines.append(f"- {task['id']}　目标 {', '.join(task['targets'])}　前置任务 {deps}")
        if not snapshot["plan"]:
            lines.append("全部函数只读，无编码任务。")
        lines.extend(["", "请复核复用依据、校验归属、失败路径和测试预期。工具仅核对结构与摘要。",
                      "", f"待确认 SHA-256　`{snapshot['sha256']}`", ""])
        return "\n".join(lines)
    if args.command == "freeze":
        result = freeze(snapshot, args.approved_sha256)
    else:
        result = generate(snapshot, read_design(args.frozen), args.approved_sha256)
        if args.command == "skeleton":
            return skeleton(result)
        if args.command == "verify":
            changes = {}
            if result["tasks"]:
                if not args.bodies:
                    raise Blocked("有变更任务时须提供 --bodies")
                changes = prepare(result, args.bodies, args.clang, args.build_dir / "compile_commands.json",
                                  args.copy.resolve())
            return verify(doc, args, changes)
        if args.command in ("check", "apply"):
            mirror = args.copy.resolve() if args.copy else None
            root = args.root.resolve()
            if mirror:
                compare(root, mirror, {})
            changes = prepare(result, args.bodies, args.clang, args.compile_commands, mirror)
            if mirror:
                changes = {mirror / path.relative_to(root): pair for path, pair in changes.items()}
            diff = preview(changes)
            if args.command == "apply":
                apply_changes(changes)
            return diff or "无代码差异"
    return json.dumps(result, ensure_ascii=False, indent=2) + "\n"


def auxiliary_commands(groups):
    from .reuse import CATEGORIES
    reuse = groups.add_parser("reuse", help="查询、分析与记录复用机会").add_subparsers(dest="command", required=True)
    for name in ("search", "analyze", "record"):
        action = reuse.add_parser(name)
        action.add_argument("--library", type=Path, required=True)
        action.add_argument("--category", choices=CATEGORIES, required=True)
        action.add_argument("--tags", nargs="+", required=True)
        if name != "search":
            action.add_argument("input", type=Path)
        if name == "record":
            action.add_argument("--common", required=True)
            action.add_argument("--variation", required=True)
        if name == "analyze":
            action.add_argument("-o", "--output", type=Path)
    server = groups.add_parser("mcp").add_subparsers(dest="command", required=True).add_parser("serve")
    server.add_argument("input", type=Path)
    workspace = groups.add_parser("workspace").add_subparsers(dest="command", required=True).add_parser("create")
    workspace.add_argument("source", type=Path)
    workspace.add_argument("output", type=Path)
    export = groups.add_parser("handoff").add_subparsers(dest="command", required=True).add_parser("export")
    for option in ("--frozen", "--evidence", "--diff", "--output"):
        export.add_argument(option, type=Path, required=True)
    export.add_argument("--approved-sha256", required=True)
    audit = groups.add_parser("audit").add_subparsers(dest="command", required=True)
    deps = audit.add_parser("dependencies")
    deps.add_argument("input", type=Path)
    deps.add_argument("--root", type=Path, required=True)
    deps.add_argument("--compile-commands", type=Path)
    deps.add_argument("--includes", type=Path)
    branches = audit.add_parser("conditions")
    branches.add_argument("before", type=Path)
    branches.add_argument("after", type=Path)


def auxiliary_output(args):
    if args.group == "reuse":
        from .reuse import analyze, record, report, search
        query = args.library, args.category, args.tags
        if args.command == "search":
            return search(*query)
        doc = read_design(args.input)
        if args.command == "record":
            return record(doc, *query, args.common, args.variation)
        matches = analyze(doc, *query)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(report(doc, args.category, args.tags, matches))
        return matches
    if args.command == "serve":
        try:
            from .server import serve
        except ModuleNotFoundError as exc:
            raise Blocked(f"MCP 依赖缺失，安装 .[mcp] 后重试。{exc}") from exc
        return serve(args.input)
    if args.command == "create":
        from .workspace import create_workspace
        return create_workspace(args.source, args.output)
    if args.command == "export":
        from .handoff import export_handoff
        return str(export_handoff(args.frozen, args.approved_sha256, args.evidence, args.diff, args.output))
    from .dependencies import inspect_dependencies, compare_conditions
    if args.command == "conditions":
        return compare_conditions(args.before.read_text("utf-8-sig"), args.after.read_text("utf-8-sig"))
    doc = read_design(args.input)
    issues = list(problems(doc, allow_pending=True))
    if issues:
        raise Blocked("\n".join(issues))
    return inspect_dependencies(args.root, doc, args.compile_commands, args.includes)


def main():
    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="acf")
    groups = parser.add_subparsers(dest="group", required=True)
    auxiliary_commands(groups)
    for group, commands in (("design", ("validate", "render", "review", "freeze")),
                            ("task", ("generate",)), ("implementation", ("skeleton", "check", "apply", "verify"))):
        actions = groups.add_parser(group).add_subparsers(dest="command", required=True)
        for name in commands:
            action = actions.add_parser(name)
            action.add_argument("input", type=Path, nargs="?", default=Path("design.json"))
            action.add_argument("--root", type=Path, required=name not in ("validate", "render"))
            action.set_defaults(output=None)
            if name not in ("validate", "apply", "verify"):
                action.add_argument("-o", "--output", type=Path, required=name in ("freeze", "generate"))
            if name == "freeze" or group != "design":
                action.add_argument("--approved-sha256", required=True)
            if group != "design":
                action.add_argument("--frozen", type=Path, required=True)
            if name in ("check", "apply", "verify"):
                action.add_argument("--bodies", type=Path, required=name != "verify")
                action.add_argument("--clang", default=os.environ.get("ACF_CLANG", "clang++"))
            if name in ("check", "apply"):
                action.add_argument("--compile-commands", type=Path)
                action.add_argument("--copy", type=Path)
            if name == "verify":
                for option in ("--build-dir", "--copy", "--evidence"):
                    action.add_argument(option, type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.group in ("mcp", "workspace", "handoff", "audit", "reuse"):
            result = auxiliary_output(args)
            if result is not None:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        doc = read_design(args.input)
        if args.command in ("validate", "render"):
            issues = list(problems(doc, args.root, allow_pending=args.command == "render"))
            if issues:
                print("\n".join(issues), file=sys.stderr)
                return 1
            if args.command == "validate":
                print("结构与引用检查通过。" + ("已核对来源文件哈希。" if args.root else "未核对源码。"))
                return 0
            report = render(doc, args.root is not None)
        else:
            report = workflow_output(args, doc)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="") as stream:
                stream.write(report)
        else:
            print(report.replace("\r\n", "\n"))
        return 0
    except Blocked as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
