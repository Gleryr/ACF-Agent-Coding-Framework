"""从同一份设计生成审阅文档与步骤图。"""
from html import escape


LABELS = dict(availability="本地可用性", boundary="依赖边界", local_validation="本地验证",
              intranet="内网验证", deferred="待补验条款",
              ctest="CTest 用例", editable_scope="写入权限", task_id="任务组", depends_on="依赖函数",
              no_checks_reason="无需校验的理由", review="设计评审依据",
              project="项目", baseline="基线", scope="范围", unchanged="保持不变",
              id="编号", name="名称", description="业务需求", question="决策问题",
              resolution="处理方案", status="状态", path="文件", symbol="符号", reuse="复用依据",
              responsibility="职责", dependencies="依赖", module="所属模块", ownership="所有权与生命周期",
              operation="操作", members="成员", class_id="所属类", mode="实现方式", file="目标文件",
              requirements="需求", sources="源码依据", preconditions="调用前提", algorithm="算法与数据结构",
              state="状态与副作用", failure="失败处理", permission="允许修改", risk="风险",
              performance="性能约束", action="执行内容", next="后续步骤", condition="条件",
              owner="负责位置", basis="依据", effect="处理结果", given="前提", when="操作",
              expected="预期结果", function_id="被测函数", functions="函数", method="验证方法",
              tests="测试", mandatory="必验", sha256="SHA-256")


def cell(value):
    if isinstance(value, list):
        return "<br>".join(map(cell, value)) or "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    return escape(value).replace("|", "&#124;").replace("\n", "<br>")


def table(rows):
    if not rows:
        return ["无", ""]
    keys = list(dict.fromkeys(k for row in rows for k in row))
    return [" | ".join(LABELS[k] for k in keys), " | ".join(["---"] * len(keys)),
            *[" | ".join(cell(row.get(k, "—")) for k in keys) for row in rows], ""]


def render(doc, checked=False):
    out = [f"# {cell(doc['title'])}", "", f"{doc['id']} · 第 {doc['revision']} 版 · 设计审阅稿",
           "", "> " + ("已核对来源文件哈希。" if checked else "未检查来源文件哈希。")
           + " 本报告不代表用户批准或测试通过。", ""]
    if any(d["status"] == "pending" for d in doc["decisions"]):
        out.extend(["**存在待确认决策，暂不可编码。**", ""])
    out.extend(["## 工程范围", "", *table([doc["context"]])])
    if doc.get("sdks"):
        out.extend(["## SDK 隔离与补验", "", *table(doc["sdks"])])
    for key, title in [("requirements", "需求"), ("decisions", "业务决策"), ("sources", "源码与复用"),
                       ("modules", "模块职责"), ("classes", "类与成员")]:
        if doc[key]:
            out.extend(["## " + title, "", *table(doc[key])])
    out.extend(["## 函数详细设计", ""])
    for fn in doc["functions"]:
        out.extend(["### " + fn["id"], "", "<pre>" + escape(fn["signature"]) + "</pre>", "",
                    "设计项 | 内容", "--- | ---"])
        for key, value in fn.items():
            if key not in ("id", "signature", "steps", "checks", "pseudocode"):
                out.append(f"{LABELS[key]} | {cell(value)}")
        if "pseudocode" in fn:
            out.extend(["", "#### 伪代码", "", "<pre>" + escape(fn["pseudocode"]) + "</pre>"])
        out.extend(["", "#### 执行路径", "", *table(fn["steps"]), "```mermaid", "flowchart TD"])
        for step in fn["steps"]:
            key = step["id"]
            label = escape(" ".join(step["action"].split())).replace('"', "&quot;")
            out.append(f'    {key}["{key}<br/>{label}"]')
            for target in step["next"]:
                out.append(f"    {key} --> {target}")
        out.extend(["```", "", "#### 校验归属", "", *table(fn["checks"])])
    out.extend(["## 测试设计", "", *table(doc["tests"]), "## 验收条件", "", *table(doc["acceptance"])])
    return "\n".join(out)
