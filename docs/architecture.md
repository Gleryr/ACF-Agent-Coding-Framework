# ACF architecture

ACF coordinates local, design-first changes. The design contract connects requirements, source evidence, implementation tasks, and acceptance criteria. The Python CLI validates the contract and manages the artifacts. Its structured editor supports a limited set of C++ changes.

## Design contract and reuse

[The JSON Schema](../acf/design.schema.json) defines the project context, requirements, decisions, source references, module and class responsibilities, function contracts, tests, and acceptance criteria. Function contracts record preconditions, execution steps, state changes, failure behavior, risks, and the ownership and basis of checks. Tests specify the initial condition, action, and expected outcome. Acceptance criteria link those tests to functions and requirements.

Validation checks structure, IDs, references, flow reachability, and acceptance coverage. With a source root, it also verifies the hashes of cited files. The design author and approver inspect the real call paths, ownership, lifecycle, and failure semantics. A source hash establishes file identity, and the reviewer establishes whether the cited symbol supports the design.

The local reuse catalog tracks observations in four categories, `library`, `template`, `pattern`, and `test`. Search ranks each design's latest record in the selected category by shared tags. Analysis surfaces records from other designs as candidates. Verify the candidate's responsibilities, callers, lifecycle, and failure behavior before adopting it. Record the parts that can be reused and the variations that matter.

## Approval and write scope

`acf design review` derives an ordered task plan and a SHA-256 digest from the design, resolved source root, plan, and target file baselines. An approver communicates the reviewed digest through a trusted channel. The CLI checks that digest on freeze and checks both the digest and the frozen snapshot before task generation or implementation. If the design or bound baseline changes, review the new snapshot. The digest checks integrity. The calling workflow establishes who can approve and who can write.

The task bundle carries approved edit targets, read-only function context, tests, and acceptance links. The structured editor accepts `modify` with `function_body` for existing definitions and `add` with `new_function` for simple free functions in new `.cpp` files. It requires a unique exact signature for an existing definition and uses Clang to verify that each supplied body stays inside the approved braces. Existing edited files require UTF-8 with BOM. Headers, build files, declaration changes, and other edit types need a separately authorized workflow.

`acf workspace create` captures a source baseline and a candidate copy outside the input tree. A clean Git source can also produce a detached worktree. Use the baseline as the review root and apply edits to the candidate copy. With `--copy`, the editor checks that both trees match before preparing changes. Without it, `implementation apply` can write directly to the supplied root. Writes are staged per file and have no multi-file transaction. Use trusted local inputs and give workers only the filesystem and process access their role requires. ACF's checks cover operations performed through its CLI.

## Read-only MCP

Install the optional `mcp` extra and run `acf mcp serve design.json` to expose a local stdio server bound to the design loaded at startup. It offers `validate_design`, `render_design`, and `get_function`. Validation through MCP checks the design without a source root. Approval, writes, builds, and evidence export use the CLI. Give the server only a design that its connected client may read.

## Verification and handoff

The verifier compares the candidate tree against the baseline plus the prepared changes, then runs CMake and CTest using a separately configured build directory. It collects build and test logs, JUnit results when available, and outcomes tied to acceptance IDs. Unbound, skipped, or deferred checks can leave acceptance criteria unverified. Dependency and condition audits supply clues that reviewers can trace back to source and build evidence.

`acf handoff export` creates a local package containing the frozen design, supplied diff, evidence, `review-guide.md`, and a SHA-256 manifest. The exporter checks the approved digest on the frozen design and evidence, then hashes the files it received. The independent reviewer checks the actual diff and test assertions, records findings by acceptance ID, and makes a release recommendation. Review and authorize any external transfer of the package.

See the [agent workflow](agent-workflow.md) for the command sequence and role responsibilities.
