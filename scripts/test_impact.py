"""Select deterministic CI suites from changed repository paths."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestImpact:
    backend_mode: str
    backend_paths: tuple[str, ...]
    frontend_mode: str
    frontend_filters: tuple[str, ...]
    compose_changed: bool
    tooling_changed: bool


def _append_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _existing_path(root: Path, value: str) -> str | None:
    return value if (root / value).exists() else None


def select_impact(
    changed_files: Iterable[str],
    *,
    root: Path = Path("."),
) -> TestImpact:
    """Map changed paths to the smallest safe backend and frontend suites.

    Shared backend foundations, API contracts, migrations, workspace
    configuration, workflows and unknown runtime paths deliberately fall
    back to full checks. Silently running a narrow suite is riskier than
    paying the full-suite cost for those changes.
    """

    backend_full = False
    backend_paths: list[str] = []
    frontend_full = False
    frontend_filters: list[str] = []
    compose_changed = False
    tooling_changed = False

    for raw_path in changed_files:
        path = raw_path.strip().replace("\\", "/").removeprefix("./")
        if not path:
            continue

        # API 文档包含对外契约和运行时下载工件，变更须验证双端完整门禁。
        if path in {
            "docs/api/API-CONTRACT.md",
            "docs/api/EVENTS.md",
            "docs/api/OPENAPI-31.json",
        }:
            backend_full = True
            frontend_full = True
            continue
        if (
            path.startswith("docs/")
            or path in {"README.md", "README.en.md", "AGENTS.md", "CLAUDE.md"}
        ):
            continue
        if path == "Makefile":
            tooling_changed = True
            continue
        if path.startswith("infra/"):
            compose_changed = True
            if path.startswith("infra/acceptance/") and path.endswith(".py"):
                tooling_changed = True
            continue
        if path.startswith("scripts/"):
            tooling_changed = True
            continue
        if path.startswith(".github/workflows/"):
            backend_full = True
            frontend_full = True
            compose_changed = True
            tooling_changed = True
            continue

        if path.startswith("Service/app/modules/"):
            parts = path.split("/")
            domain = parts[3] if len(parts) > 4 else ""
            candidates = (
                f"Service/tests/unit/{domain}",
                f"Service/tests/integration/{domain}",
            )
            matched = [item for item in candidates if _existing_path(root, item)]
            if domain and matched:
                for item in matched:
                    _append_unique(backend_paths, item)
                contract_lock = _existing_path(
                    root,
                    "Service/tests/integration/contracts/test_openapi_lock.py",
                )
                if contract_lock:
                    _append_unique(backend_paths, contract_lock)
            else:
                backend_full = True
            continue

        if path.startswith(("Service/tests/unit/", "Service/tests/integration/")):
            selected = _existing_path(root, path)
            if selected:
                _append_unique(backend_paths, selected)
            else:
                backend_full = True
            continue

        if path.startswith("Service/"):
            backend_full = True
            if path.startswith(("Service/contracts/", "Service/migrations/")):
                frontend_full = True
            continue

        if path.startswith("vue/admin/"):
            _append_unique(frontend_filters, "@wa/admin")
            continue
        if path.startswith("vue/daili/"):
            _append_unique(frontend_filters, "@wa/daili")
            continue
        if path.startswith("vue/moban/vuedemo/"):
            _append_unique(frontend_filters, "@wa/vuedemo")
            continue
        if path.startswith("packages/api-client/"):
            for package in ("@wa/api-client", "@wa/admin", "@wa/daili", "@wa/vuedemo"):
                _append_unique(frontend_filters, package)
            continue
        if path.startswith("packages/ui/"):
            for package in ("@wa/ui", "@wa/admin", "@wa/daili", "@wa/vuedemo"):
                _append_unique(frontend_filters, package)
            continue
        if path.startswith("packages/features/"):
            for package in ("@wa/features", "@wa/admin", "@wa/daili", "@wa/vuedemo"):
                _append_unique(frontend_filters, package)
            continue
        if path.startswith(("vue/", "packages/")):
            frontend_full = True
            continue
        if path.startswith("tooling/"):
            tooling_changed = True
            continue
        if path in {
            "package.json",
            "pnpm-lock.yaml",
            "pnpm-workspace.yaml",
            "tsconfig.json",
        } or path.startswith(("eslint", "vitest", "vite.")):
            frontend_full = True
            continue
        if path.endswith((".md", ".png", ".svg", ".json")) and "/" not in path:
            continue

        # New or unknown executable paths must not disappear from CI.
        backend_full = True
        frontend_full = True

    if backend_full:
        backend_paths = ["Service/tests"]
        backend_mode = "full"
    elif backend_paths:
        backend_mode = "affected"
    else:
        backend_mode = "none"

    if frontend_full:
        frontend_filters = []
        frontend_mode = "full"
    elif frontend_filters:
        frontend_mode = "affected"
    else:
        frontend_mode = "none"

    return TestImpact(
        backend_mode=backend_mode,
        # CI 在 Service 目录执行 pytest；候选存在性仍按仓库根检查。
        backend_paths=tuple(path.removeprefix("Service/") for path in backend_paths),
        frontend_mode=frontend_mode,
        frontend_filters=tuple(frontend_filters),
        compose_changed=compose_changed,
        tooling_changed=tooling_changed,
    )


def _git_changed_files(root: Path, base: str, head: str) -> list[str]:
    if not base or set(base) == {"0"}:
        return ["__unknown_full_ci__"]
    completed = subprocess.run(
        [
            "git",
            "diff",
            "--name-only",
            "--diff-filter=ACDMRTUXB",
            f"{base}...{head}",
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.splitlines()


def _write_github_output(path: Path, impact: TestImpact) -> None:
    values = {
        "backend_mode": impact.backend_mode,
        "backend_paths": " ".join(impact.backend_paths),
        "frontend_mode": impact.frontend_mode,
        "frontend_filters": " ".join(impact.frontend_filters),
        "compose_changed": str(impact.compose_changed).lower(),
        "tooling_changed": str(impact.tooling_changed).lower(),
    }
    with path.open("a", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={value}\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--changed-file", action="append", default=[])
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()

    changed = list(args.changed_file)
    if args.base:
        changed.extend(_git_changed_files(args.root, args.base, args.head))
    if not changed:
        changed = ["__unknown_full_ci__"]

    impact = select_impact(changed, root=args.root)
    if args.github_output:
        _write_github_output(args.github_output, impact)
    print(json.dumps(asdict(impact), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
