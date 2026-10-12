# Project Agent Rules

T01 is accepted, and T02 P1-P5 plus P5b MFA step-up are implemented and accepted (2026-09-21 through 2026-09-27; evidence in `docs/WORK-LOG.md` and `docs/delivery/TASKS.md`). Maintenance and regression fixes within this accepted scope are allowed when requested. T03+ and new product capabilities remain gated on user-approved scope, decisions, contracts, and task plans.

## Read First

1. `docs/README.md`
2. `docs/product/DECISIONS.md`
3. `docs/AI-RULES.md`
4. The relevant feature, flow, state, data, API, acceptance, and task documents linked by `docs/traceability.json`.

## Working Boundaries

- Root README files and screenshots are reference evidence, not executable setup instructions or proof of implementation.
- Do not assume the two source families are separate products, different versions, or an approved merged product.
- Do not implement product code until the user approves the relevant scope, decisions, contracts, and task plan.
- Do not build account theft, impersonated security verification, deceptive device linking, credential cloning, unauthorized restoration, number enumeration, or platform-control evasion.
- Keep source observations separate from proposed requirements and designs. Never invent unseen screenshot behavior or claim to recover absent source code.
- Preserve original assets and unrelated user changes. Make manual edits minimal and exact-match (Edit tool or asserted script replacements). Prefer available discovery tools; use `rg` when those tools are unavailable.
- This directory is the approved product repository (DEC10 repository part, remote `github.com/BiaogeAI002/whatapp`). Stage only explicitly named files and review the staged set before committing; never commit the user's uncommitted changes; no force-push over history. When a worktree coexists with the main checkout, follow `superpowers:using-git-worktrees` discipline: preserve user changes with a path-scoped stash plus backup before syncing main — never a bare `git stash`.
- After implementation is authorized: use small TDD tasks, test public functions and failures, mock external services, enforce separate 80% line/branch coverage gates, and test tenant isolation in API, jobs, exports, media, and realtime events.
- Never report a product test, provider integration, build, or deployment as passing without executing and inspecting its actual result.
- Update documentation and traceability with behavior changes. Mark tasks complete only when acceptance evidence exists.
- Review `docs/quality/FLOW-WALKTHROUGHS.md` and `docs/product/SOURCE-FIELD-DISPOSITIONS.md` for each affected feature. Structural link coverage is not semantic or implementation acceptance. A documentation-fix request does not approve pending product decisions.

These project rules do not override higher-priority platform instructions or the user's explicit current request.
