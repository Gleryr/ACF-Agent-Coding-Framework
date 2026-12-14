"""绑定设计、源码和执行顺序。摘要须由外部可信渠道确认。"""
import copy
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
from pathlib import Path

from .design import problems


class Blocked(Exception):
    """设计尚不能交给编码人员。"""


def digest(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def target_hash(root, fn):
    relative = Path(fn["file"])
    path = (root / relative).resolve()
    if relative.anchor or not path.is_relative_to(root):
        raise Blocked(f"{fn['id']} 目标文件越界")
    if fn["operation"] == "add" and not path.exists():
        return None
    if not path.is_file():
        raise Blocked(f"{fn['id']} 找不到目标文件 {relative}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan_tasks(doc):
    active = [fn for fn in doc["functions"] if fn["operation"] != "keep"]
    owners = {fn["id"]: fn.get("task_id", fn["id"]) for fn in active}
    for fn in active:
        if fn.get("task_id") in owners:
            raise Blocked(f"{fn['id']} 的任务组编号与函数编号冲突")
    groups = {}
    for fn in active:
        key = fn["id"]
        if not fn["checks"] and not fn.get("no_checks_reason"):
            raise Blocked(f"{key} 缺少校验归属或免检依据")
        if not fn.get("review"):
            raise Blocked(f"{key} 缺少设计评审依据，请说明复用、失败路径与风险结论")
        if key in fn.get("depends_on", []):
            raise Blocked(f"{key} 自身依赖循环")
        groups.setdefault(owners[key], []).append(key)

    graph = {key: set() for key in groups}
    for fn in active:
        task = owners[fn["id"]]
        for ref in fn.get("depends_on", []):
            # 保留的函数已存在，同组函数共同交付。
            if ref in owners and owners[ref] != task:
                graph[task].add(owners[ref])
    try:
        order = TopologicalSorter({k: sorted(graph[k]) for k in sorted(graph)}).static_order()
        return [dict(id=k, depends_on=sorted(graph[k]), targets=groups[k]) for k in order]
    except CycleError as exc:
        raise Blocked("任务依赖循环 " + " → ".join(exc.args[1])) from exc


def candidate(doc, root):
    root = root.resolve()
    if not root.is_dir():
        raise Blocked("目标目录不存在")
    errors = list(problems(doc, root))
    if errors:
        raise Blocked("\n".join(errors))
    linked = {test for ac in doc["acceptance"] for test in ac["tests"]}
    for test in doc["tests"]:
        if test["id"] not in linked:
            raise Blocked(f"{test['id']} 未关联验收条款")
    snapshot = dict(format="acf-0.2", design=copy.deepcopy(doc), root=str(root),
                    plan=plan_tasks(doc),
                    baseline={fn["id"]: target_hash(root, fn) for fn in doc["functions"]})
    snapshot["sha256"] = digest(snapshot)
    return snapshot


def freeze(snapshot, approved):
    if approved != snapshot["sha256"]:
        raise Blocked("批准摘要与当前设计或基线不一致，请重新评审")
    return snapshot


def generate(current, frozen, approved):
    freeze(current, approved)
    if digest(current) != digest(frozen):
        raise Blocked("冻结记录与当前设计、任务或源码不一致")
    doc = current["design"]
    tasks = []
    for entry in current["plan"]:
        ids = entry["targets"]
        targets = [fn for fn in doc["functions"] if fn["id"] in ids]
        ac = [item for item in doc["acceptance"] if set(ids).intersection(item["functions"])]
        tasks.append(dict(entry, targets=targets,
                          tests=[test for test in doc["tests"] if test["function_id"] in ids],
                          acceptance=ac))
    # 跨任务验收仍引用完整设计，其他函数的上下文不扩大本任务权限。
    return dict(design_id=doc["id"], revision=doc["revision"], approved_sha256=approved,
                root=current["root"], baseline=current["baseline"],
                read_only_functions=[fn for fn in doc["functions"] if fn["operation"] == "keep"],
                context={key: doc[key] for key in ("context", "decisions", "sources", "requirements",
                                                   "modules", "classes", "sdks") if key in doc}, tasks=tasks)
