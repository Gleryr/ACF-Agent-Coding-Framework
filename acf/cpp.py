"""以批准的函数签名定位 C++ 实现，仅替换花括号之间的字节。"""
import codecs
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .workflow import Blocked
from .verify import compile_flags


def targets(bundle):
    groups = {}
    root = Path(bundle["root"])
    for task in bundle["tasks"]:
        for fn in task["targets"]:
            scope = {"modify": "function_body", "add": "new_function"}.get(fn["operation"])
            if not scope or fn.get("editable_scope") != scope:
                raise Blocked(f"{fn['id']} 缺少匹配的结构化修改权限")
            path = (root / fn["file"]).resolve()
            if not path.is_relative_to(root) or path.suffix.lower() != ".cpp" or ":" in path.name:
                raise Blocked(f"{fn['id']} 只允许目标目录内的 .cpp")
            if fn["operation"] == "add" and bundle["baseline"][fn["id"]] is not None:
                raise Blocked(f"{fn['id']} 新函数仅支持新建文件")
            groups.setdefault(path, []).append(fn)
    if not groups:
        raise Blocked("没有可写目标")
    return groups


def skeleton(bundle):
    parts = []
    for functions in targets(bundle).values():
        for fn in functions:
            parts.append(f"// {fn['file']} · {fn['id']}.cpp.body\n{fn['signature']}\n"
                         "{\n    // 仅提交花括号内的实现\n}\n")
    return "\n".join(parts)


def parse(data, path, clang, flags, functions):
    # 使用标准输入，避免检查阶段写入工程。引号包含相对于目标目录解析。
    args = [clang, "-std=c++11", "-fexceptions", "-fsyntax-only", "-Werror=return-type",
            "-iquote", str(path.parent), "-Xclang", "-ast-dump=json", "-x", "c++", "-"]
    # Qt 头的全量语法树很大，按名称筛出候选后仍按原始签名确认重载。
    names = set()
    for fn in functions:
        match = re.search(r"(\w+)\s*\(", fn["signature"])
        if not match:
            raise Blocked(f"{fn['id']} 无法识别函数名")
        names.add(match.group(1))
    nodes = {}
    decoder = json.JSONDecoder()
    for name in sorted(names):
        cmd = args[:-1] + flags + ["-Xclang", "-ast-dump-filter=" + name, "-"]
        proc = subprocess.run(cmd, input=data, capture_output=True)
        if proc.returncode:
            raise Blocked(f"{path} 解析失败\n" + proc.stderr.decode("utf-8", "replace"))
        text = proc.stdout.decode("utf-8")
        pos = 0
        while pos < len(text):
            if text[pos].isspace():
                pos += 1
                continue
            node, pos = decoder.raw_decode(text, pos)
            if node.get("name") == name and node.get("kind") in ("FunctionDecl", "CXXMethodDecl"):
                nodes[(name, node["id"])] = node
    return {"kind": "TranslationUnitDecl", "inner": list(nodes.values())}


def definitions(node):
    kind = node.get("kind")
    if kind in ("FunctionDecl", "CXXMethodDecl") and not node.get("isImplicit"):
        for child in node.get("inner", []):
            if child.get("kind") == "CompoundStmt":
                yield node, child
    elif kind in ("TranslationUnitDecl", "NamespaceDecl", "CXXRecordDecl", "LinkageSpecDecl"):
        for child in node.get("inner", []):
            yield from definitions(child)


def locate(tree, data, fn):
    found = []
    for node, body in definitions(tree):
        points = [node["loc"], node["range"]["begin"], body["range"]["begin"], body["range"]["end"]]
        if any("offset" not in p or "includedFrom" in p for p in points):
            continue
        _, start, left, right = (p["offset"] for p in points)
        if data[left:left+1] != b"{" or data[right:right+1] != b"}":
            continue
        if data[start:left].strip() == fn["signature"].strip().encode("utf-8"):
            found.append((left + 1, right))
    if len(found) != 1:
        raise Blocked(f"{fn['id']} 签名匹配 {len(found)} 个定义，需要唯一、完整且未展开宏的定义")
    return found[0]


def replacement(folder, key, newline):
    path = (folder / f"{key}.cpp.body").resolve()
    if not path.is_relative_to(folder):
        raise Blocked(f"{key} 实现文件越界")
    text = path.read_text("utf-8-sig").strip("\n")
    if not text.strip() or any(token in text for token in ("#", "%:", "??=", "_Pragma", "__pragma", "\x00")):
        raise Blocked(f"{key} 函数体为空或含不支持的预处理标记")
    return newline + text.encode().replace(b"\n", newline) + newline


def compose(path, original, functions, folder, clang, flags):
    if original is None:
        signatures = [fn["signature"].strip() for fn in functions]
        for signature in signatures:
            if not re.fullmatch(r"[\w \t*&]+\([\w \t,*&]*\)", signature, re.ASCII):
                raise Blocked("新文件仅支持简单自由函数签名")
        data = codecs.BOM_UTF8 + "".join(s + "\n{\n}\n" for s in signatures).encode()
        # 非 void 空骨架没有返回值，先按确定的字节布局填写，再交给编译器。
        spans = [(m.start()+1, m.end()-1) for m in re.finditer(rb"\{\n\}", data)]
    else:
        if not original.startswith(codecs.BOM_UTF8):
            raise Blocked(f"{path} 缺少 UTF-8 BOM，不能在函数范围外改变编码")
        original.decode("utf-8-sig")
        data = original
        tree = parse(data, path, clang, flags, functions)
        spans = [locate(tree, data, fn) for fn in functions]

    result = bytearray()
    cursor = 0
    expected = {}
    for (left, right), fn in sorted(zip(spans, functions), key=lambda pair: pair[0]):
        if left < cursor:
            raise Blocked("多个任务修改同一范围")
        result.extend(data[cursor:left])
        begin = len(result)
        newline = b"\r\n" if b"\r\n" in data else b"\n"
        result.extend(replacement(folder, fn["id"], newline))
        expected[fn["id"]] = begin, len(result)
        cursor = right
    result.extend(data[cursor:])
    output = bytes(result)
    if original == output:
        return output
    tree = parse(output, path, clang, flags, functions)
    for fn in functions:
        if locate(tree, output, fn) != expected[fn["id"]]:
            raise Blocked(f"{fn['id']} 实现越出原函数体")
    return output


def prepare(bundle, folder, clang, database=None, mirror=None):
    changes = {}
    for path, functions in targets(bundle).items():
        original = path.read_bytes() if path.exists() else None
        sha = hashlib.sha256(original).hexdigest() if original is not None else None
        if any(bundle["baseline"][fn["id"]] != sha for fn in functions):
            raise Blocked(f"{path} 源码基线已变化")
        target = mirror / path.relative_to(bundle["root"]) if mirror else path
        flags = compile_flags(database, target) if database else []
        output = compose(target, original, functions, folder.resolve(), clang, flags)
        changes[path] = original, output
    return changes


def preview(changes):
    lines = []
    for path, (before, after) in changes.items():
        lines.extend(difflib.unified_diff((before or b"").decode("utf-8").splitlines(True),
                                          after.decode("utf-8").splitlines(True),
                                          str(path) if before else "/dev/null", str(path)))
    return "".join(lines)


def apply_changes(changes):
    # 全批次通过检查后，在同目录暂存并逐文件替换。不同文件间没有事务保证。
    staged = {}
    try:
        for path, (before, after) in changes.items():
            if before == after:
                continue
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                staged[path] = Path(stream.name)
                stream.write(after)
        for path in staged:
            original = changes[path][0]
            if (path.read_bytes() if path.exists() else None) != original:
                raise Blocked(f"{path} 写入前源码已变化")
        for path, temp in staged.items():
            before = changes[path][0]
            if before is None:
                os.link(temp, path)
            else:
                if path.read_bytes() != before:
                    raise Blocked(f"{path} 写入前源码已变化")
                os.replace(temp, path)
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)
