"""按项目保存观察记录。标签仅用于定位历史设计，不推断语义等价。"""
from pathlib import Path
import json

from .design import problems, read_design
from .workflow import Blocked, digest


CATEGORIES = {"library": "公共实现", "template": "结构模板", "pattern": "行为模式", "test": "测试场景"}


def normalized(category, tags):
    if category not in CATEGORIES:
        raise Blocked(f"未知复用类别 {category}")
    values = sorted({tag.strip().casefold() for tag in tags if tag.strip()})
    if not values:
        raise Blocked("至少指定一个有意义的标签")
    return values


def latest(library: Path, category):
    if library.exists() and not library.is_dir():
        raise Blocked(f"复用库应为目录 {library}")
    history = {}
    for path in sorted(library.glob(f"{category}.*.json")):
        row = read_design(path)
        try:
            key = row["design_id"]
            if row["category"] != category or not isinstance(row["revision"], int):
                raise ValueError("类别或版本不匹配")
            if key not in history or row["revision"] > history[key]["revision"]:
                history[key] = row
        except (KeyError, TypeError, ValueError) as exc:
            raise Blocked(f"无法读取复用记录 {path}，{exc}") from exc
    return history


def record(doc, library, category, tags, common, variation):
    issues = list(problems(doc))
    if issues:
        raise Blocked("\n".join(issues))
    tags = normalized(category, tags)
    if not common.strip() or not variation.strip():
        raise Blocked("须说明可复用部分和变化点")
    key, revision = doc["id"], doc["revision"]
    previous = latest(library, category).get(key)
    if previous and previous["revision"] >= revision:
        raise Blocked(f"{key} 已有相同或更高版本的 {category} 记录")
    row = dict(status="observed", design_id=key, revision=revision, design_sha256=digest(doc),
               title=doc["title"], project=doc["context"]["project"], category=category, tags=tags,
               common=common.strip(), variation=variation.strip(),
               targets=[dict(file=fn["file"], signature=fn["signature"]) for fn in doc["functions"]],
               acceptance=[ac["id"] for ac in doc["acceptance"]])
    library.mkdir(parents=True, exist_ok=True)
    path = library / f"{category}.{key}.{revision}.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(row, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return row


def search(library, category, tags):
    wanted = set(normalized(category, tags))
    matches = []
    for row in latest(library, category).values():
        shared = sorted(wanted.intersection(row["tags"]))
        if shared:
            matches.append(dict(row, shared_tags=shared))
    return sorted(matches, key=lambda item: (-len(item["shared_tags"]), item["design_id"]))


def analyze(doc, library, category, tags):
    issues = list(problems(doc, allow_pending=True))
    if issues:
        raise Blocked("\n".join(issues))
    return [dict(row, status="candidate") for row in search(library, category, tags)
            if row["design_id"] != doc["id"]]


def report(doc, category, tags, matches):
    lines = [f"# {doc['title']} · 复用机会分析", "",
             f"{doc['id']} 第 {doc['revision']} 版 · {CATEGORIES[category]} · "
             + "、".join(normalized(category, tags)), "", "## 本次范围", "", doc["context"]["scope"], ""]
    for fn in doc["functions"]:
        lines.append(f"- {fn['id']}　{fn['responsibility']}　`{fn['file']}`")
    if not matches:
        lines.extend(["", "未匹配其他设计。可以保留独立实现。"])
    for item in matches:
        lines.extend(["", f"## 候选 {item['design_id']} · {item['title']}（第 {item['revision']} 版）", "",
                      "共同标签　" + "、".join(item["shared_tags"]), "",
                      "历史可复用部分　" + item["common"], "", "历史变化点　" + item["variation"], "",
                      f"设计摘要　`{item['design_sha256']}`", ""])
        for fn in item["targets"]:
            lines.append(f"- `{fn['file']}` · `{fn['signature']}`")
    lines.extend(["", "## 评审边界", "",
                  "先核实场景独立性、实际调用路径与失败语义。标签匹配仅供定位。"
                  "是否提取公共实现、试用模板或重构由用户另行决定。", ""])
    return "\n".join(lines)
