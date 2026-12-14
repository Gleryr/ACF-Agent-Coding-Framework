# ACF · Agent Coding Framework

[![Tests](https://github.com/Gleryr/ACF-Agent-Coding-Framework/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Gleryr/ACF-Agent-Coding-Framework/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-238636)](LICENSE)

**让编码助手按设计修改指定的 C++ 函数，再用代码差异和测试结果验收。**

ACF 是一套本地命令行工具。你可以和 AI 一起确定业务规则、允许修改的函数及验收条件，再由开发者或任意编码助手提交实现。ACF 用 Clang 核对修改范围，并把验收条款关联到实际测试结果。整个流程无需模型账号或 API 密钥。

[English](README.md) · [快速开始](#快速开始) · [完整操作流程](docs/agent-workflow.md) · [架构说明](docs/architecture.md)

## 一次改动，回答两个问题

假设要把 `Score(int points)` 的返回值限制在 0 到 100 之间。评审时约定**只能修改函数体**，保留原签名和已有的上下限常量。

```diff
 int Score(int points)
 {
+    if (points < kMinimumScore) {
+        return kMinimumScore;
+    }
+    if (points > kMaximumScore) {
+        return kMaximumScore;
+    }
     return points;
 }
```

**有没有改到别处？** ACF 通过 Clang AST 定位获准修改的函数，替换函数体后重新解析。验证时，它会根据原始副本和获准的函数体计算预期结果，再逐文件比对候选目录。即使五个测试全部通过，私自改动其他位置的常量也会导致差异检查失败。

**改完是否符合需求？** [示例设计](examples/score/design.json)把两条验收标准关联到五个 [CTest 用例](examples/score/tests/CMakeLists.txt)。

| 验收条款 | 输入 | 预期输出 |
| --- | --- | --- |
| AC-01 · 区间内的分数保持原值 | `0`、`42`、`100` | `0`、`42`、`100` |
| AC-02 · 越界时返回最近的边界值 | `-5`、`123` | `0`、`100` |

用例缺失或跳过时，对应条款会保留为未验证。测试断言是否真正覆盖了需求，仍需审阅者判断。

[原始代码](examples/score/source/Score.cpp) · [提交的函数体](examples/score/bodies/FUNC-01.cpp.body) · [演示脚本](examples/score/demo.py)

## 快速开始

### 只用 Python 查看设计

在 Python 3.10 及以上版本的虚拟环境中，从仓库根目录运行以下命令。

```sh
python -m pip install .
acf design validate examples/score/design.json --root examples/score/source
acf design render examples/score/design.json --root examples/score/source -o score-review.md
```

打开 `score-review.md`，查看执行路径、每个判断的依据以及测试与验收条款的对应关系。重复运行时请更换输出文件名，ACF 会保留已有报告。

### 运行完整 C++ 示例

准备 C++11 工具链、Clang、CMake/CTest 3.21 及以上版本和 Ninja。Windows 下使用开发者命令行。若 PATH 中找不到 `clang++`，将 `ACF_CLANG` 设为其可执行文件路径。

```sh
python examples/score/demo.py
```

演示脚本使用仓库提供的函数体，**仅对固定示例模拟批准**。脚本会在临时目录创建候选副本、构建、运行测试并导出审阅包，完成后清理临时目录。原始源码保持不变。

```text
Score demo: 5/5 tests passed. Temporary review package created.
```

## 在实际项目中使用

```mermaid
flowchart LR
    A[详细设计] --> B[人工批准]
    B --> C[冻结设计并生成任务]
    C --> D[预览候选差异]
    D --> E[构建与测试]
    E --> F[独立验收]
```

| 阶段 | 重点核对 | 命令 |
| --- | --- | --- |
| 设计 | 业务需求、上游保证、失败路径、允许修改的范围 | `design validate`、`design review` |
| 批准 | 绑定设计、源码基线和任务计划的摘要 | `design freeze`、`task generate` |
| 实现 | 函数体和独立副本中的实际差异 | `implementation check`、`implementation apply` |
| 验证 | 文件哈希、编译日志、JUnit 结果与未验证条款 | `implementation verify` |
| 审阅 | 冻结设计、实际差异和证据清单 | `handoff export` |

[操作指南](docs/agent-workflow.md)列出了完整命令。[角色说明](skills/README.md)可分别交给设计、编码和验收人员或不同的 AI 助手。

### 可选工具

- **排查重复校验**。用 `acf audit dependencies` 查看头文件和编译依赖，用 `acf audit conditions` 找出变化的条件。变量改名也可能触发提示，删除判断前需要核实真实调用路径。
- **查找复用机会**。用 `acf reuse search` 和 `acf reuse analyze` 按标签查找历史设计。核对差异后，可用 `acf reuse record` 记录经验。
- **通过 MCP 查询设计**。安装 `python -m pip install ".[mcp]"`，让 stdio 客户端从仓库根目录启动 `acf mcp serve examples/score/design.json`。服务仅提供设计校验、文档渲染和函数查询。

## 使用边界

- 摘要可以识别输入变化，无法证明批准人身份。审批记录应由实现者之外的可信渠道保管。
- ACF 不提供系统级隔离。仅运行可信工程的构建与测试。工作副本可能包含 Git 忽略的文件，审阅包可能包含本地路径和敏感日志，分享前请检查。
- 修改已有 C++ 源码要求 UTF-8 BOM 且函数定义能唯一定位。当前支持部分编译参数，多文件写入没有事务回滚。

## 开发与测试

```sh
python -m pip install ".[mcp]"
python -m unittest discover -s tests -v
```

缺少 Clang 或 MCP 依赖时，部分测试可能跳过，请核对测试输出。

[贡献指南](CONTRIBUTING.md) · [更新记录](CHANGELOG.md) · [依赖清单](docs/dependencies.md) · [MIT 许可证](LICENSE) © 2026 Gleryr
