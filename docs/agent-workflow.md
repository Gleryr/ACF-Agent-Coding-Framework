# Agent workflow

The design author investigates and proposes changes. The approver confirms scope and the reviewed digest. The implementation worker writes approved changes and gathers evidence. The independent reviewer examines the candidate and records acceptance results. Assign independent review to someone who did not implement the change.

## 1. Establish the baseline and review the design

Confirm the intended source copy and project instructions. Create a run directory outside the source tree, then use its `source` directory as the baseline and its `candidate` directory for the implementation.

```sh
acf workspace create project checkout-run
```

Read the relevant interfaces, implementations, callers, and tests. If using a reuse catalog, run `acf reuse search` or `acf reuse analyze` with a category and tags. Check candidate reuse against the current code before recording the rationale in the design.

Prepare `design.json` with source hashes, ownership of checks, failure paths, and expected outcomes tied to acceptance IDs. Specify a CTest name in each test's `ctest` field when automated verification will use that test. Record deferred acceptance criteria when a dependency cannot be exercised in the current environment.

```sh
acf design validate design.json --root checkout-run/source
acf design review design.json --root checkout-run/source -o review.md
```

Ask the approver to review the design, task plan, and SHA-256 in `review.md`. In the commands below, `$APPROVED_SHA256` is the digest received from that approver through a trusted channel.

## 2. Freeze and implement

```sh
acf design freeze design.json --root checkout-run/source --approved-sha256 "$APPROVED_SHA256" -o frozen.json
acf task generate design.json --root checkout-run/source --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" -o tasks.json
acf implementation skeleton design.json --root checkout-run/source --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" -o skeleton.cpp
```

Follow the task order and write the approved function bodies to files named `<function-id>.cpp.body` in `bodies`. The skeleton shows the signatures and body file names. Use the check command to save the proposed diff. Add `--compile-commands` with a database for the candidate tree when the Clang check needs build-specific definitions or include paths.

```sh
acf implementation check design.json --root checkout-run/source --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" --bodies bodies --copy checkout-run/candidate -o candidate.diff
acf implementation apply design.json --root checkout-run/source --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" --bodies bodies --copy checkout-run/candidate
```

Keep the baseline intact through verification. If the approved scope or baseline changes, repeat design review before implementing the affected changes.

## 3. Collect build and test evidence

Configure the project's CMake build using `checkout-run/candidate` and a generator that exports `compile_commands.json`. Put the build and evidence directories outside both source trees. The build database must contain one entry for every function file listed in the design. Use the project's supported toolchain and enable the tests referenced by the acceptance criteria.

```sh
acf implementation verify design.json --root checkout-run/source --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" --bodies bodies --copy checkout-run/candidate --build-dir checkout-run/build --evidence checkout-run/evidence
```

Review the actual build and test output. Report failed criteria, skipped tests, and deferred or otherwise unverified criteria with their evidence or the reason evidence is unavailable. When verification writes an evidence report, it can be handed off with any available logs even if verification could not pass.

## 4. Hand off for independent acceptance

```sh
acf handoff export --frozen frozen.json --approved-sha256 "$APPROVED_SHA256" --evidence checkout-run/evidence --diff candidate.diff --output checkout-run/handoff
```

Open `review-guide.md` in the handoff directory. Check the manifest and compare the digest to the trusted approval record. Read the frozen design and actual diff before comparing findings with the automated verdict. Trace the requirements through the source and check the available build logs, test results, and assertions. For each acceptance ID, record the expected behavior, actual outcome, evidence, and status. Include the file and symbol for each finding and identify any remaining work required for release. Export stays local. Check artifacts for sensitive content and obtain authorization before sharing them externally.

See the [architecture](architecture.md) for the CLI's supported edit scope and verification boundaries.
