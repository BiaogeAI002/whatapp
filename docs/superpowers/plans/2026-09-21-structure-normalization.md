# Structure Normalization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Normalize the accepted T01/T02-P1 skeleton into stable domain and test boundaries without changing runtime behavior, API, migrations, or generated contracts.

**Architecture:** Preserve top-level `Service/`, `vue/`, `packages/`, and evidence directories. Split only the oversized identity service into focused modules behind the existing `service.py` facade, organize tests by unit/integration responsibility, and give all three Vue apps the same `app/` plus `features/auth/` layout.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, pytest, Vue 3, Vite, Vitest, pnpm workspace.

## Global Constraints

- No API path, DTO, database model, Alembic revision, OpenAPI lock, or generated client semantic change.
- Preserve imports through `app.modules.identity.service` as a compatibility facade.
- Do not move original `展示/` evidence or rename accepted top-level roots.
- Final verification must include backend tests/static checks, OpenAPI regeneration diff, API-client checks, and all three frontend lint/typecheck/test/build commands.

### Task 1: Lock Structure Rules

**Files:**
- Create: `Service/tests/unit/test_structure_contract.py`
- Modify: `docs/architecture/ARCHITECTURE.md`

- [x] Assert identity service modules and layered test roots exist, and oversized compatibility files stay below fixed line limits.
- [x] Run the test and confirm it fails on the current flat structure.
- [x] Document dependency direction and file-size split rules.

### Task 2: Split Identity Services

**Files:**
- Create: `Service/app/modules/identity/repository.py`
- Create: `Service/app/modules/identity/services/{common,sessions,authentication,enrollment,rotation}.py`
- Modify: `Service/app/modules/identity/service.py`
- Modify: identity unit tests

- [x] Move query/view helpers into repository/common modules.
- [x] Move session, authentication, enrollment, and rotation use cases into focused modules.
- [x] Keep `service.py` as the public compatibility facade.
- [x] Run identity unit and integration tests.

### Task 3: Layer Tests

**Files:**
- Move tests under `Service/tests/unit/{core,contracts,identity,migrations}` and `Service/tests/integration/{contracts,identity}`.
- Keep: `Service/tests/conftest.py`

- [x] Move files by responsibility and update path calculations.
- [x] Confirm pytest collection and full suite behavior are unchanged.

### Task 4: Normalize Vue App Source Trees

**Files:**
- Move router to `src/app/router/index.ts`.
- Move layout to `src/app/layout/LayoutView.vue`.
- Move login to `src/features/auth/views/LoginView.vue`.
- Modify app imports and tests in admin, daili, and vuedemo.

- [x] Apply identical source layout to all three apps.
- [x] Run each app lint/typecheck/test/build.

### Task 5: Verify No Drift

- [x] Run full backend tests, Ruff, mypy, and lock check.
- [x] Regenerate OpenAPI and API client to temporary files and require zero diff.
- [x] Run API client/features/UI checks and all frontend builds.
- [x] Update work log with exact results and commit the refactor.
