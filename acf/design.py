"""设计结构、引用和覆盖关系检查。"""
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator


SCHEMA = json.loads(Path(__file__).with_name("design.schema.json").read_text("utf-8"))


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复 JSON 字段 {key}")
        result[key] = value
    return result


def read_design(path):
    return json.loads(path.read_text("utf-8"), object_pairs_hook=unique_keys)


def check_flow(function):
    steps = {row["id"]: row for row in function["steps"]}
    todo = [function["steps"][0]["id"]]
    reached = set()
    while todo:
        key = todo.pop()
        if key in reached:
            continue
        reached.add(key)
        if key not in steps:
            yield f"{function['id']} 引用了不存在的步骤 {key}"
        else:
            todo.extend(steps[key]["next"])
    for key in sorted(steps.keys() - reached):
        yield f"{key} 从入口不可达"


def problems(doc, root=None, allow_pending=False):
    errors = list(Draft202012Validator(SCHEMA).iter_errors(doc))
    if errors:
        for error in errors:
            yield f"{error.json_path} {error.message}"
        return

    groups = {key: rows for key, rows in doc.items() if isinstance(rows, list)}
    seen = {doc["id"]}
    for rows in groups.values():
        for row in rows:
            for item in [row, *row.get("steps", []), *row.get("checks", [])]:
                if item["id"] in seen:
                    yield f"重复编号 {item['id']}"
                seen.add(item["id"])
    index = {key: {r["id"]: r for r in rows} for key, rows in groups.items()}

    def references(row, field, group):
        values = row[field]
        for key in values if isinstance(values, list) else [values]:
            if key not in index[group]:
                yield f"{row['id']} 的 {field} 未找到 {key}"

    for sdk in doc.get("sdks", []):
        yield from references(sdk, "deferred", "acceptance")
    for decision in doc["decisions"]:
        if not allow_pending and decision["status"] != "confirmed":
            yield f"{decision['id']} 待确认"
    for cls in doc["classes"]:
        yield from references(cls, "module", "modules")
    implemented = set()
    for fn in doc["functions"]:
        yield from references(fn, "module", "modules")
        yield from references(fn, "requirements", "requirements")
        yield from references(fn, "sources", "sources")
        if "depends_on" in fn:
            yield from references(fn, "depends_on", "functions")
        if fn["operation"] != "add" and not fn["sources"]:
            yield f"{fn['id']} 缺少现有实现依据"
        if "class_id" in fn:
            yield from references(fn, "class_id", "classes")
            cls = index["classes"].get(fn["class_id"])
            if cls and cls["module"] != fn["module"]:
                yield f"{fn['id']} 与所属类模块不一致"
        implemented.update((req, fn["id"]) for req in fn["requirements"])
        yield from check_flow(fn)
    for test in doc["tests"]:
        yield from references(test, "function_id", "functions")
    covered = set()
    for ac in doc["acceptance"]:
        for field in ("requirements", "functions", "tests"):
            yield from references(ac, field, field)
        for key in ac["tests"]:
            test = index["tests"].get(key)
            if test and test["function_id"] not in ac["functions"]:
                yield f"{ac['id']} 测试 {key} 与验收函数不匹配"
        links = {(req, fn) for req in ac["requirements"] for fn in ac["functions"]} & implemented
        if {r for r, _ in links} != set(ac["requirements"]) or {k for _, k in links} != set(ac["functions"]):
            yield f"{ac['id']} 需求和函数关联不一致"
        covered.update(links)
    for req, fn in sorted(implemented - covered):
        yield f"{req} 的 {fn} 缺少验收条款"
    for key in sorted(index["requirements"].keys() - {r for r, _ in implemented}):
        yield f"{key} 缺少关联函数"

    if root:
        root = root.resolve()
        for row in doc["sources"]:
            path = (root / row["path"]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                yield f"{row['id']} 源文件越界或不存在"
            elif "sha256" not in row:
                yield f"{row['id']} 缺少 SHA-256"
            elif hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"].lower():
                yield f"{row['id']} 源文件基线已变化"
