# ACF · Agent Coding Framework

[![Tests](https://github.com/Gleryr/ACF-Agent-Coding-Framework/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Gleryr/ACF-Agent-Coding-Framework/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-238636)](LICENSE)

**Give a coding agent a function to change, a boundary to respect, and tests to satisfy.**

ACF is a local CLI for reviewing and verifying C++ changes. It turns a design contract into function-level tasks, checks proposed edits with Clang, and connects each acceptance criterion to test results. A developer or any coding agent can supply the implementation. No API key is required.

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Agent workflow](docs/agent-workflow.md) · [Architecture](docs/architecture.md)

## One change, two checks

Suppose `Score(int points)` should return a value between 0 and 100. The reviewer approves changes **inside the function body only**. The signature and the two existing constants must stay intact.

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

**Did the edit stay in scope?** ACF locates the approved definition in the Clang AST, replaces the body, and parses the result again. During verification it compares the entire candidate tree against the baseline plus those edits. Changing a constant elsewhere would fail this comparison, even if all five tests passed.

**Does it behave as agreed?** The [design](examples/score/design.json) links two requirements to five [CTest cases](examples/score/tests/CMakeLists.txt).

| Criterion | Inputs | Expected outputs |
| --- | --- | --- |
| AC-01 · Preserve values in range | `0`, `42`, `100` | `0`, `42`, `100` |
| AC-02 · Clamp values outside the range | `-5`, `123` | `0`, `100` |

A missing or skipped test leaves its criterion unverified. A reviewer still needs to check that the assertions cover the intended behavior.

[Original C++](examples/score/source/Score.cpp) · [Proposed body](examples/score/bodies/FUNC-01.cpp.body) · [Demo runner](examples/score/demo.py)

## Quick start

### Inspect a design with Python alone

Use Python 3.10+ in an activated virtual environment. Run from the repository root.

```sh
python -m pip install .
acf design validate examples/score/design.json --root examples/score/source
acf design render examples/score/design.json --root examples/score/source -o score-review.md
```

Open `score-review.md` to inspect the execution paths, rationale for each check, and test mapping. Choose a new output name on repeat runs. Some diagnostics and report headings are in Chinese.

### Run the C++ demo

Install a C++11 toolchain, Clang, CMake/CTest 3.21+ and Ninja. Use a developer shell on Windows. If `clang++` is outside your PATH, set `ACF_CLANG` to its executable path.

```sh
python examples/score/demo.py
```

The demo uses a supplied implementation and simulates approval **only for this fixture**. It builds a temporary candidate, runs the tests, exports a review bundle, then removes the temporary directory. The original file stays unchanged.

```text
Score demo: 5/5 tests passed. Temporary review package created.
```

## Use ACF with your own project

```mermaid
flowchart LR
    A[Design] --> B[Human approval]
    B --> C[Frozen tasks]
    C --> D[Candidate diff]
    D --> E[Build and test]
    E --> F[Independent review]
```

| Stage | What to inspect | Commands |
| --- | --- | --- |
| Design | Requirements, existing guarantees, failure paths and permitted edits | `design validate`, `design review` |
| Approval | The exact digest of the design, source baseline and task plan | `design freeze`, `task generate` |
| Implementation | The proposed bodies and diff on an isolated copy | `implementation check`, `implementation apply` |
| Verification | File hashes, build logs, JUnit results and unverified criteria | `implementation verify` |
| Review | The frozen design, actual diff and evidence manifest | `handoff export` |

Follow the [step-by-step workflow](docs/agent-workflow.md) for the full commands. The [role guides](skills/README.md) separate design, implementation and review without tying them to a particular model.

### Optional tools

- **Investigate a guard.** `acf audit dependencies` gathers include and build context. `acf audit conditions` flags changed conditions for review. A variable rename can trigger a match.
- **Find prior work.** `acf reuse search` and `acf reuse analyze` locate related designs by tag. Record an observation with `acf reuse record` after reviewing the differences.
- **Query a design over MCP.** Install `python -m pip install ".[mcp]"`. Configure a stdio client to launch `acf mcp serve examples/score/design.json` from the repository root. The server exposes read-only validation, rendering and function lookup.

## Limits and trust

- A digest detects changes to approved inputs. It cannot authenticate the approver. Keep approval records outside the implementer's control.
- ACF is not a sandbox. Run trusted builds only. Workspaces can include ignored files, and review bundles can contain local paths and sensitive logs.
- Existing C++ edits require a UTF-8 BOM and a unique matching definition. Only a subset of compiler flags is supported. Multi-file writes have no transactional rollback.

## Development

```sh
python -m pip install ".[mcp]"
python -m unittest discover -s tests -v
```

Check for skipped tests when Clang or MCP dependencies are unavailable.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Dependencies](docs/dependencies.md) · [MIT License](LICENSE) © 2026 Gleryr
