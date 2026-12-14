"""从现有源码和构建工件收集只读依赖线索。"""
from collections import Counter
import codecs
import os
from pathlib import Path
import re

from .verify import compile_flags
from .workflow import Blocked


_CMAKE_COMMANDS = {
    "add_dependencies", "add_library", "add_executable", "add_subdirectory", "find_dependency",
    "find_package", "include", "include_directories", "link_libraries", "target_compile_definitions",
    "target_include_directories", "target_link_libraries", "target_sources",
}
_CMAKE_TOKENS = re.compile(
    r'(?P<comment>\#\[(?P<comment_eq>=*)\[.*?\](?P=comment_eq)\]|\#[^\n]*)'
    r'|\[(?P<arg_eq>=*)\[.*?\](?P=arg_eq)\]|"(?:\\.|[^"\\])*"'
    r'|(?:\\.|[^\s()#\"\\])+|[()]',
    re.DOTALL,
)
_CPP_TOKENS = re.compile(
    r'(?P<directive>^[ \t]*\#[^\r\n\\]*(?:\\(?:\r?\n|.)[^\r\n\\]*)*)'
    r'|(?P<comment>//[^\r\n\\]*(?:\\(?:\r?\n|.)[^\r\n\\]*)*|/\*[\s\S]*?\*/)'
    r'|(?:u8|u|U|L)?R"(?P<raw_delimiter>[^\s()\\]{0,16})\([\s\S]*?\)(?P=raw_delimiter)"'
    r'|(?:u8|u|U|L)?"(?:\\[\s\S]|[^"\\])*"|(?:u8|u|U|L)?' + r"'(?:\\[\s\S]|[^'\\])*'"
    r'|\w+|>>=|<<=|->\*|<=>|\.\.\.|::|->|\+\+|--|&&|\|\||<<|>>|[=!<>+\-*/%&|^]=|\S',
    re.MULTILINE,
)
_LITERAL_INCLUDE = re.compile(r'^\s*\#\s*include\s*(?:"([^"\r\n]+)"|<([^>\r\n]+)>)')
_SHOW_INCLUDES = re.compile(r"^\s*(?:Note:\s*including file:|注意[:：]\s*包含文件[:：])([ \t]*)(\S.*)$")


def _cmake_commands(path: Path, root: Path) -> list[dict]:
    if not path.is_file():
        return []
    if not path.resolve().is_relative_to(root):
        raise Blocked(f"CMake 文件越界 {path}")
    source = path.read_text("utf-8-sig")
    tokens = (token for token in _CMAKE_TOKENS.finditer(source) if token.lastgroup != "comment")
    commands = []
    for name, opening in zip(tokens, tokens):
        if opening.group() != "(":
            continue
        depth = 1
        for token in tokens:
            if token.group() == "(":
                depth += 1
            elif token.group() == ")":
                depth -= 1
                if depth == 0:
                    command = name.group().lower()
                    if command in _CMAKE_COMMANDS:
                        commands.append(dict(file=path.relative_to(root).as_posix(), command=command,
                                             line=source.count("\n", 0, name.start()) + 1,
                                             text=source[name.start():token.end()]))
                    break
    return commands


def _source_includes(source: str) -> list[dict]:
    rows = []
    for token in _CPP_TOKENS.finditer(source):
        if token.lastgroup != "directive":
            continue
        match = _LITERAL_INCLUDE.match(token.group())
        if match:
            rows.append(dict(line=source.count("\n", 0, token.start()) + 1,
                             header=match[1] or match[2], kind="quoted" if match[1] else "angle"))
    return rows


def _include_log(path: Path) -> list[dict]:
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        source = data.decode("utf-16")
    else:
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            if os.name != "nt":
                raise
            source = data.decode("mbcs")
    entries = []
    chain = {}
    for number, line in enumerate(source.splitlines(), 1):
        match = _SHOW_INCLUDES.match(line)
        if not match:
            chain.clear()
            continue
        depth = max(0, len(match[1].expandtabs()) - 1)
        header = match[2].rstrip()
        entries.append(dict(line=number, depth=depth, path=header, parent_line=chain.get(depth - 1)))
        chain = {level: index for level, index in chain.items() if level < depth}
        chain[depth] = number
    return entries


def inspect_dependencies(root: Path, doc: dict, database: Path | None = None,
                         includes: Path | None = None) -> dict:
    """按设计列出相关文件、编译参数、CMake 声明和需要人工核对的校验依据。"""
    root = root.resolve()
    if not root.is_dir():
        raise Blocked("目标目录不存在")
    files = {}
    cmake_by_path = {}
    sources = {row["id"]: row for row in doc.get("sources", [])}
    for function in doc["functions"]:
        relative = Path(function["file"])
        path = (root / relative).resolve()
        if relative.anchor or not path.is_relative_to(root):
            raise Blocked(f"{function['id']} 目标文件越界")
        key = path.relative_to(root).as_posix()
        if key not in files:
            flags = error = None
            if database is not None:
                try:
                    flags = compile_flags(database, path)
                except Blocked as exc:
                    error = str(exc)
                except (KeyError, TypeError, IndexError) as exc:
                    raise ValueError(f"编译数据库条目格式无效 {database}") from exc
            cmake = []
            for folder in path.parents:
                config = folder / "CMakeLists.txt"
                if config not in cmake_by_path:
                    cmake_by_path[config] = _cmake_commands(config, root)
                cmake.extend(cmake_by_path[config])
                if folder == root:
                    break
            present = path.is_file()
            files[key] = dict(source_present=present,
                              source_includes=_source_includes(path.read_text("utf-8-sig")) if present else [],
                              compile_flags=flags, compile_error=error, cmake=cmake, functions=[])
        files[key]["functions"].append(dict(
            id=function["id"], operation=function["operation"],
            checks=function["checks"], no_checks_reason=function.get("no_checks_reason"),
            sources=[sources[source_id] for source_id in function.get("sources", []) if source_id in sources],
        ))
    return dict(root=str(root), files=files,
                compile_database=str(database.resolve()) if database is not None else None,
                include_log=str(includes.resolve()) if includes is not None else None,
                show_includes=_include_log(includes) if includes is not None else [],
                limitations=[
                    "CMake 记录来自目标文件的祖先 CMakeLists.txt，仅反映文件中的声明。",
                    "源码包含线索仅涵盖字面 #include，实际启用条件及搜索结果需人工核对。",
                    "/showIncludes 仅记录已有日志中的包含项，翻译单元及构建结果需人工核对。",
                    "checks 为设计提供的校验归属和依据，可达性及上游保证需人工核对。",
                ])


def _conditions(source: str):
    tokens = [token for token in _CPP_TOKENS.finditer(source) if token.lastgroup not in ("comment", "directive")]
    for index, keyword in enumerate(tokens[:-1]):
        kind = keyword.group()
        if kind not in ("if", "for", "while", "switch") or tokens[index + 1].group() != "(":
            continue
        depth = 0
        separators = []
        for end in range(index + 2, len(tokens)):
            value = tokens[end].group()
            if value == ")" and depth == 0:
                break
            if value in ("(", "[", "{"):
                depth += 1
            elif value in (")", "]", "}"):
                depth -= 1
            elif value == ";" and depth == 0:
                separators.append(end)
        else:
            continue
        first, last = index + 2, end
        if kind == "for":
            if len(separators) != 2:
                continue
            first, last = separators[0] + 1, separators[1]
        if first >= last:
            continue
        condition = source[tokens[first].start():tokens[last - 1].end()]
        identity = kind, tuple(token.group() for token in tokens[first:last])
        yield identity, dict(kind=kind, condition=condition, line=source.count("\n", 0, keyword.start()) + 1)


def compare_conditions(before: str, after: str) -> list[dict]:
    """按词法条件及次数标记新增候选。宏、三元表达式及可达性需人工核对。"""
    counts = Counter(identity for identity, _ in _conditions(before))
    added = []
    for identity, condition in _conditions(after):
        if counts[identity] > 0:
            counts[identity] -= 1
        else:
            added.append(condition)
    return added
