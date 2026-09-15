# Agent Quality V1 Implementation Plan

> For agentic workers: use the test-driven-development and verification-before-completion workflows. Execute locally; use requesting-code-review for the final independent read-only review. No Git operations are authorized in the parent repository.

**Goal:** Build an offline, reviewable Codex hook toolkit without installing or trusting hooks on the user's behalf.

**Architecture:** A reusable Node.js runner accepts official lifecycle events. An explicit registry pins each participating project's configuration digest. Project configuration selects context and built-in checks, never executable commands. Candidate global hook registration remains outside Codex's discovery directories until user review.

**Tech Stack:** Node.js 22, standard library, node:test. No downloaded dependencies, product scaffolding, global configuration changes, or additional skills.

## Global Constraints

- User authorized tooling implementation and review, not product implementation or hook trust.
- Product decisions remain pending; no changes to PRD/API/state/data semantics.
- Resolve projects using an explicit canonical root allowlist, not the parent Git root.
- Reject symlinked input/state paths and traversal. Bound reads, scans and context output.
- Never read transcripts, credentials, environment files or arbitrary project scripts.
- No network, subprocess execution, package installation, automatic formatting or approval overrides in the runtime.
- Reuse installed generic skills via recommendations. Recommendations are not proof of activation.
- Distinguish structure checks, semantic review and actual product tests.
- Do not install into ~/.codex or project .codex. Generate review candidates only.
- Separate toolkit line/branch coverage gates, each >=80%.

## Approved First-Version Scope

The latest request approves the three-part first version described in conversation: context loading, automatic checks, and failure feedback. This is not the earlier broad A0-A4 roadmap. Arbitrary build/test commands, product contract adapters, CI integration, permission interception, automatic skill installation and automatic narrative handoff generation are not in V1.

## Task 1: Safe Project Access and Built-In Checks

Files: `tooling/agent-quality/src/project.mjs`, `checks.mjs`, and `tests/project.test.mjs`, `tests/checks.test.mjs`.

Interfaces: `loadProject(registryPath, cwd)` returns an approved project or null; `snapshot(project)` returns path/digest pairs; `runChecks(project)` returns per-check statuses. `readProject(project, relativePath)` reads bounded regular UTF-8 files within the explicit root.

- [x] Write tests for registry digest pinning, traversal/symlinks, limits, missing files, JSON equivalence and traceability structure.
- [x] Run focused tests; direct/in-process Node runner confirmed assertions fail because implementation is absent. Default subprocess sandbox output was insufficient; see review notes.
- [x] Implement only the specified interfaces, with fixed built-in check types (`json`, `json-equal`, `traceability`).
- [x] Re-run focused tests; intentional contract drift fails and restoration passes.

## Task 2: Lifecycle, State and CLI

Files: `tooling/agent-quality/src/state.mjs`, `hooks.mjs`, `cli.mjs`, and `tests/hooks.test.mjs`, `tests/cli.test.mjs`.

Interfaces: `handleEvent(event, options)` returns an official hook response; options provide registry and state paths. CLI `hook` reads JSON stdin, `check` runs checks explicitly, `candidate` prints registration JSON. State is per canonical root and session, with exclusive locking and atomic writes.

- [x] Write failing lifecycle tests: no-op outside allowlist, context routing, change detection without edit events, failure continuation, bounded retries, malformed input, stale/corrupt state and session isolation.
- [x] Run focused tests and confirm the failure cause.
- [x] Implement SessionStart/UserPromptSubmit/PostToolUse/PreCompact/Stop. Use filesystem snapshots instead of pretending every tool payload identifies all edits.
- [x] Verify resumed sessions do not reset unfinished change baselines. Require new verification after file content changes.
- [x] Test CLI as a subprocess with synthetic official event payloads, without running nested Codex or trusting hooks.

## Task 3: Project Adapter, Review Candidates and Documentation

Files: `agent-quality.json`, `tooling/agent-quality/deployment/projects.candidate.json`, `global-hooks.candidate.json`, toolkit README, project handoff, review report and work log.

- [x] Configure explicit project docs and existing skill names; exclude external article as automatic instruction input.
- [x] Generate candidate hook definitions and pin configuration checksum. Do not activate them.
- [x] Run `node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .` (two configured checks passed).
- [x] Run coverage command (27 tests passed at this checkpoint, line 100%, branch 92.91%; later review regressions require rerun).
- [x] Independent read-only code review focused on trust, filesystem boundaries, false passes, loops and data exposure. Four findings reproduced and fixed; final 31 tests pass, line 100%, branch 93.54%.
- [x] Publish reviewable paths, actual results and deferred live acceptance in `tooling/agent-quality/REVIEW.md`. No claim of live Codex hook activation.

## Acceptance Examples

```js
assert.equal(handleEvent(stopAfterInvalidJson, options).decision, 'block');
assert.equal(handleEvent(stopAfterRepair, options).decision, undefined);
assert.equal(loadProject(registryPath, unrelatedDirectory), null);
assert.throws(() => readProject(project, '../outside.txt'));
```

Tests use disposable fixtures, never corrupt the real product documents. Review must distinguish local JSON/event replay from actual Codex host invocation.
