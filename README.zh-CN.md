# ACF · Agent Coding Framework

[MIT 许可证](LICENSE) · 版权所有 © 2026 Gleryr

[English](README.md) · [架构](docs/architecture.md) · [操作流程](docs/agent-workflow.md)

ACF 将确认过的设计转成函数级任务，限制 C++ 修改范围，并用独立副本构建和验证。实现可以由开发者或任意编码助手提供，无需模型账号或 API 密钥。

## 跑一次完整示例

[评分示例](examples/score/design.json)要求把输入限制在 0 到 100，保留原有函数签名与常量。可对照[原函数](examples/score/source/Score.cpp)和[提交的函数体](examples/score/bodies/FUNC-01.cpp.body)。

在 Python 3.10 及以上版本的虚拟环境中，从仓库根目录执行。完整示例需要 C++11 工具链、Clang、Ninja、CMake 和 CTest 3.21 以上版本。Windows 使用开发者命令行，找不到 clang++ 时设置 ACF_CLANG。

```sh
python -m pip install .
acf design validate examples/score/design.json --root examples/score/source
python examples/score/demo.py
```

演示仅为固定样例模拟批准。它在临时目录创建双副本、检查并应用函数体，运行五个 CTest 用例，导出审阅包并清理临时文件。成功时显示 `Score demo: 5/5 tests passed`。

## 实际项目

- 在设计中写明职责、已有保证、失败行为、修改权限和测试断言。由用户确认审阅稿对应的摘要，交接冻结设计。
- 在候选副本上预览、写入和验证。审查人独立查看差异与测试断言，再对照工具结论。可参考[角色说明](skills/README.md)。
- 安装 `python -m pip install ".[mcp]"` 后可通过 stdio 客户端运行 `acf mcp serve examples/score/design.json`，提供只读查询。
- 执行 `python -m unittest discover -s tests -v` 运行测试。缺少 Clang 或 MCP 依赖时对应测试可能跳过。

摘要不证明审批人身份，也不提供系统级权限隔离。仅运行可信工程。C++ 编辑要求 UTF-8 BOM 和可唯一定位的定义，编译参数仅支持部分子集，多文件写入没有事务回滚。工作区可能包含被忽略文件，审阅包可能包含敏感路径和日志，分享前须检查。
