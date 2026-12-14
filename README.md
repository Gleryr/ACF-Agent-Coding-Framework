# ACF · Agent Coding Framework

A model-agnostic framework for contract-driven software development with AI agents.

[MIT License](LICENSE) · Copyright © 2026 Gleryr

[简体中文](README.zh-CN.md) · [Architecture](docs/architecture.md) · [Agent workflow](docs/agent-workflow.md)

ACF turns a reviewed design into scoped C++ edits and local verification evidence. A person or a coding agent can supply the implementation. No model account or API key is required.

**Try one change:** keep scores between 0 and 100 while preserving the existing signature and constants. Inspect the [design](examples/score/design.json), [original function](examples/score/source/Score.cpp), and [proposed body](examples/score/bodies/FUNC-01.cpp.body).

## Quick start

Use Python 3.10+ in a virtual environment. Run from the repository root. For the demo, put Clang (`clang++` or set `ACF_CLANG`), Ninja, CMake/CTest 3.21+ and a C++11 toolchain on PATH. On Windows use a developer shell.

```sh
python -m pip install .
acf design validate examples/score/design.json --root examples/score/source
python examples/score/demo.py
```

The demo simulates approval **only for the bundled fixture**. It creates temporary copies, edits the candidate, runs five CTest cases, exports a local review package, and removes the temporary files. Expect `Score demo: 5/5 tests passed`. ACF currently emits some diagnostics and reports in Chinese.

## Use it on a real change

1. Describe the intended behavior, failure paths, allowed functions, and test assertions in a [design contract](acf/design.schema.json).
2. Review the rendered design and obtain independent approval for the exact digest. Freeze it and generate tasks.
3. Submit function bodies. Inspect the diff, apply it to a separate candidate, and compare it with the approved scope.
4. Build with CMake, run CTest, and inspect the evidence and actual assertions before accepting the result.

See the [command sequence](docs/agent-workflow.md) and optional [role guides](skills/README.md). For read-only design queries, install `python -m pip install ".[mcp]"` and start `acf mcp serve examples/score/design.json` from a stdio client.

## Boundaries

- Digests detect drift. They do not authenticate reviewers. ACF is not a sandbox. Run only trusted projects, builds and tests.
- The editor expects UTF-8 BOM C++ sources and uniquely identifiable definitions. It supports a subset of compiler flags. Multi-file writes have no transactional rollback.
- Workspaces can include ignored files. Review bundles may contain local paths and sensitive logs. Inspect before sharing.
- Run `python -m unittest discover -s tests -v` after installing the MCP extra. Clang and MCP tests can skip if their dependencies are missing.

[Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Dependencies](docs/dependencies.md)
