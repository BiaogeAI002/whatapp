# CI and persistent acceptance gates

Date: 2026-11-01.

The repository uses three feedback tiers so a 20-minute real-MySQL suite does
not run on every feature-branch update.

| Tier | Trigger | Required scope |
| --- | --- | --- |
| Fast slice | `feat/**` push, pull request, manual fast run | Ruff, mypy, impacted backend tests, impacted frontend tests and app builds, Compose config when infrastructure changes |
| Full pre-merge | `premerge` PR label, local `make check`, manual full run, or merge queue when available | full backend on real MySQL, migration down/up/check, line/branch coverage, every frontend workspace |
| Nightly / production-candidate | daily schedule and manual full run | full pre-merge scope plus persistent external acceptance health when the self-hosted acceptance runner is enabled |

## Impact selection

`scripts/test_impact.py` maps:

- `Service/app/modules/<domain>/` to matching unit and integration domains;
- an explicit backend test change to that file;
- Vue app changes to the corresponding workspace;
- shared UI/features/API client changes to their package and dependent apps.

After the 2026-11-04 audit, backend test paths are relative to the CI `Service`
working directory. Git deletion paths participate in selection. Module slices
also include the existing runtime OpenAPI lock test; the API contract, events
and downloadable OpenAPI files under `docs/api` trigger both full suites.
Workflow changes enable tooling and Compose checks as well as both full suites.
Same-domain selection still needs the cross-domain dependency work in AUD-05.
See the [audit and development tasks](../delivery/2026-11-04-AUDIT-AND-DEVELOPMENT-TASKS.md).

The following changes always run the full backend and/or frontend scope:

- `Service/migrations/`, shared `Service/app` foundations and test fixtures;
- API contracts and generated client locks;
- workspace/build configuration and workflow definitions;
- new or unknown executable paths.

The fail-safe matters: an unrecognized code path cannot silently receive a
narrow test set.

## Merge protection

Where the repository plan supports branch protection, enable the GitHub merge
queue and require the `ci-full` checks on the protected branch. The queue emits
`merge_group`, which runs the full backend and frontend jobs before merge.

The current private repository does not include GitHub branch protection.
Until that changes, add the `premerge` label to a pull request to run
`ci-full`; the reused label also runs the full suite after later commits because
the workflow subscribes to `synchronize`. A direct push to `main` runs
`ci-full` after the push, and a local `make check` remains the only automatic
pre-push gate available without GitHub Pro.

The local `make check` remains the full gate. `make check-fast` is only the
slice feedback loop.

## Persistent external environment

`make acceptance-up` starts the reusable MySQL, Evolution, private SMTP capture, ClamAV,
API/workers and a host Chrome CDP endpoint. Named volumes preserve Evolution
session data, ClamAV signatures, MySQL and provider metadata across
`make acceptance-down` / `make acceptance-up`.

Set `WA_ACCEPTANCE_RUNNER_ENABLED=true` in GitHub repository variables only
after a dedicated self-hosted runner with labels
`linux`, `x64`, `whatsapp-acceptance` is registered and the persistent
environment is running. The nightly external job then executes
`make acceptance-health` and remains skipped on hosts without an enabled
runner.

Local SMTP uses the private capture container. A real-provider smoke must override the SMTP
configuration with the dedicated acceptance mailbox and record separate
evidence. Capture delivery does not prove real delivery.
