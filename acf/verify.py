"""在独立源码副本上核对授权差异，执行 CMake 和 CTest。"""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import xml.etree.ElementTree as ET

from .workflow import Blocked


def compile_flags(database, path):
    entries = json.loads(database.read_text("utf-8-sig"))
    matches = [e for e in entries if (Path(e["directory"]) / e["file"]).resolve() == path.resolve()]
    if len(matches) != 1:
        raise Blocked(f"{path} 在编译数据库中匹配 {len(matches)} 次")
    entry = matches[0]
    if "arguments" in entry:
        args = entry["arguments"]
    elif os.name == "nt":
        # 按 Windows 引号和反斜杠规则拆分，仅提取编译上下文，绝不执行数据库里的命令。
        import ctypes
        split = ctypes.windll.shell32.CommandLineToArgvW
        split.restype = ctypes.POINTER(ctypes.c_wchar_p)
        count = ctypes.c_int()
        ptr = split(entry["command"], ctypes.byref(count))
        if not ptr:
            raise ctypes.WinError()
        try:
            args = ptr[:count.value]
        finally:
            ctypes.windll.kernel32.LocalFree(ptr)
    else:
        args = shlex.split(entry["command"])
    flags = []
    if Path(args[0]).name.lower() in ("cl", "cl.exe", "clang-cl.exe"):
        flags.extend(["-fms-compatibility-version=19.00", "-fms-extensions"])
        if any(a in ("-MD", "/MD", "/MDd", "-MDd") for a in args):
            flags.extend(["-D_MT", "-D_DLL"])
    options = {"-I": "-I", "/I": "-I", "-isystem": "-isystem", "/FI": "-include",
               "-include": "-include", "/D": "-D", "-D": "-D", "/U": "-U", "-U": "-U"}
    argv = iter(args[1:])
    for arg in argv:
        if arg.startswith("@"):
            raise Blocked("暂不支持编译器响应文件")
        for prefix, option in options.items():
            if arg.startswith(prefix):
                value = arg[len(prefix):] or next(argv, "")
                if not value:
                    raise Blocked(f"{prefix} 缺少参数")
                if option in ("-D", "-U"):
                    flags.append(option + value)
                else:
                    flags.extend([option, str((Path(entry["directory"]) / value).resolve())])
                break
    return flags


def independent_copy(root, mirror):
    if root.is_relative_to(mirror) or mirror.is_relative_to(root) or not mirror.is_dir():
        raise Blocked("需要独立的现有候选副本")


def compare(root, mirror, changes):
    independent_copy(root, mirror)
    def hashes(folder):
        manifest = {}
        for path in folder.rglob("*"):
            if path.resolve() != path:
                raise Blocked(f"副本中存在重定向路径 {path}")
            if path.is_file():
                manifest[path.relative_to(folder)] = hashlib.sha256(path.read_bytes()).hexdigest()
        return manifest

    expected = hashes(root)
    for path, (_, data) in changes.items():
        expected[path.relative_to(root)] = hashlib.sha256(data).hexdigest()
    actual = hashes(mirror)
    delta = [str(p) for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p)]
    if delta:
        raise Blocked("候选副本超出预期差异 " + ", ".join(sorted(delta)[:10]))
    return {str(k): v for k, v in actual.items()}


def results(path):
    cases = {}
    for case in ET.parse(path).iter("testcase"):
        name = case.attrib["name"]
        if name in cases:
            raise Blocked(f"CTest 用例重名 {name}")
        status = case.get("status", "run")
        if case.find("failure") is not None or case.find("error") is not None:
            cases[name] = "失败"
        elif case.find("skipped") is not None or status not in ("run", "passed"):
            cases[name] = "未验证"
        else:
            cases[name] = "通过"
    return cases


def assess(doc, cases):
    deferred = {key for sdk in doc.get("sdks", []) for key in sdk["deferred"]}
    tests = {row["id"]: cases.get(row.get("ctest"), "未验证") for row in doc["tests"]}
    outcomes = {}
    for ac in doc["acceptance"]:
        values = {tests[t] for t in ac["tests"]}
        if "失败" in values:
            outcomes[ac["id"]] = "失败"
        elif values == {"通过"} and ac["id"] not in deferred:
            outcomes[ac["id"]] = "通过"
        else:
            outcomes[ac["id"]] = "未验证"
    return outcomes


def verify(doc, args, changes):
    from .dependencies import compare_conditions

    root, mirror = args.root.resolve(), args.copy.resolve()
    build, out = args.build_dir.resolve(), args.evidence.resolve()
    if any(p.is_relative_to(r) for p in (build, out) for r in (root, mirror)):
        raise Blocked("构建和证据目录必须在两个源码目录之外")
    manifest = compare(root, mirror, changes)
    conditions = {path.relative_to(root).as_posix(): compare_conditions(
        (before or b"").decode("utf-8-sig"), after.decode("utf-8-sig"))
        for path, (before, after) in changes.items()}
    database = build / "compile_commands.json"
    flags = {fn["file"]: compile_flags(database, mirror / fn["file"]) for fn in doc["functions"]}
    out.mkdir(parents=True)
    runs = []
    cases = {}
    error = ""
    try:
        for name, cmd in [
            ("build", ["cmake", "--build", str(build)]),
            ("ctest", ["ctest", "--test-dir", str(build), "--no-tests=error",
                       "--output-on-failure", "--output-junit", str(out / "tests.xml")]),
        ]:
            with (out / (name + ".log")).open("wb") as log:
                result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
            runs.append(dict(stage=name, command=cmd, code=result.returncode))
            if name == "ctest" and (out / "tests.xml").is_file():
                cases = results(out / "tests.xml")
            if result.returncode:
                break
            if name == "build" and any(compile_flags(database, mirror / f) != opts for f, opts in flags.items()):
                raise Blocked("CMake 重新生成后编译参数变化，请重新核对")
        if compare(root, mirror, changes) != manifest:
            raise Blocked("验证期间源码发生变化")
    except (OSError, ET.ParseError, Blocked) as exc:
        error = str(exc)
        cases = {}
    outcomes = assess(doc, cases)
    mandatory = [outcomes[a["id"]] for a in doc["acceptance"] if a["mandatory"]]
    if any(run["code"] for run in runs) or "失败" in mandatory:
        verdict = "不通过"
    elif error or not cases or not mandatory or "未验证" in mandatory:
        verdict = "无法判定"
    else:
        verdict = "通过"
    evidence = dict(approved_sha256=args.approved_sha256, source=str(mirror), files=manifest,
                    compile_database=str(database), condition_candidates=conditions,
                    runs=runs, cases=cases, acceptance=outcomes, verdict=verdict, error=error)
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# {doc['title']} · 自动验证{verdict}", "", "范围仅含文件差异、构建和已绑定的测试，仍需独立设计审查。",
             "", f"批准摘要 \x60{args.approved_sha256}\x60", "", error]
    lines.extend(f"- [{run['stage']}.log]({run['stage']}.log) 退出码 {run['code']}" for run in runs)
    lines.extend(["", "## 验收条款", ""])
    for ac in doc["acceptance"]:
        lines.append(f"- {ac['id']} {outcomes[ac['id']]}　{ac['expected']}")
    lines.extend(["", "## 判断变化候选（按文件词法比较，须核对调用链）", ""])
    for file, items in conditions.items():
        for item in items:
            text = item["condition"].replace("\n", " ")
            lines.append(f"- {file} 第 {item['line']} 行　{item['kind']} `{text}`")
    lines.extend(["", "## 测试绑定", ""])
    for sdk in doc.get("sdks", []):
        if sdk["deferred"]:
            lines.append(f"- {sdk['name']} 内网补验 {', '.join(sdk['deferred'])}　{sdk['intranet']}")
    for test in doc["tests"]:
        name = test.get("ctest", "未绑定")
        lines.append(f"- {test['id']} → {name}　{cases.get(name, '未验证')}")
    (out / "acceptance.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if verdict != "通过":
        raise Blocked(f"自动验证{verdict}，见 {out / 'acceptance.md'}")
    return str(out / "acceptance.md")
