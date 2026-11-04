"""Audit the documentation corpus and the development-direction guard."""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
from pathlib import Path
from typing import Any

_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")
_FEATURE = re.compile(r"\bF\d{2}\b")
_REQUIREMENT = re.compile(r"\bF\d{2}\.\d{2}\b")
_TASK = re.compile(r"\bT\d{2}\b")


def _without_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`]*`", "", text)


def _relative_markdown_links(path: Path, text: str) -> list[str]:
    result: list[str] = []
    for match in _LINK.finditer(_without_code(text)):
        raw = match.group(1).strip()
        if raw.startswith("<") and raw.endswith(">"):
            raw = raw[1:-1]
        if raw.startswith(("http://", "https://", "mailto:", "tel:", "#")):
            continue
        target = urllib.parse.unquote(raw.split("#", 1)[0].split("?", 1)[0])
        if target:
            result.append(target)
    return result


def audit_docs(root: Path) -> dict[str, Any]:
    docs = root / "docs"
    markdown_files = sorted(docs.rglob("*.md"))
    json_files = sorted(docs.rglob("*.json"))
    other_files = sorted(
        path
        for path in docs.rglob("*")
        if path.is_file() and path.suffix.lower() not in {".md", ".json"}
    )
    errors: list[str] = []
    missing_links: list[dict[str, str]] = []
    markdown_lines = 0
    headings = 0
    relative_links = 0

    for path in markdown_files:
        text = path.read_text(encoding="utf-8")
        markdown_lines += text.count("\n") + (not text.endswith("\n"))
        headings += sum(
            1 for line in text.splitlines() if re.match(r"^#{1,6} ", line)
        )
        for target in _relative_markdown_links(path, text):
            relative_links += 1
            if not (path.parent / target).resolve().exists():
                missing_links.append(
                    {
                        "source": path.relative_to(docs).as_posix(),
                        "target": target,
                    }
                )

    json_errors: list[dict[str, str]] = []
    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            json_errors.append(
                {
                    "path": path.relative_to(docs).as_posix(),
                    "error": str(exc),
                }
            )

    traceability = json.loads(
        (docs / "traceability.json").read_text(encoding="utf-8")
    )
    features = traceability.get("features", [])
    tracked_feature_ids = {row["id"] for row in features}
    tracked_requirements = {
        requirement
        for row in features
        for requirement in row.get("requirements", [])
    }
    traceability_paths: set[str] = set()
    for feature in features:
        maintenance = feature.get("maintenance", {})
        for key in ("tests", "evidence"):
            values = maintenance.get(key, [])
            if isinstance(values, str):
                values = [item.strip() for item in values.split(";") if item.strip()]
            for value in values:
                if isinstance(value, str) and "/" in value and not value.startswith(
                    ("http://", "https://")
                ):
                    traceability_paths.add(value.split("#", 1)[0].split(":", 1)[0])

    missing_traceability_paths = sorted(
        path for path in traceability_paths if not (root / path).exists()
    )
    inventory = (docs / "product" / "FEATURE-INVENTORY.md").read_text(
        encoding="utf-8"
    )
    tasks = (docs / "delivery" / "TASKS.md").read_text(encoding="utf-8")
    rules = (docs / "AI-RULES.md").read_text(encoding="utf-8")
    feature_ids = set(_FEATURE.findall(inventory))
    requirements = set(_REQUIREMENT.findall(inventory))
    task_ids = sorted(set(_TASK.findall(tasks)))

    guard_path = docs / "delivery" / "DEVELOPMENT-DIRECTION-GUARD.md"
    if not guard_path.exists():
        errors.append("missing docs/delivery/DEVELOPMENT-DIRECTION-GUARD.md")
    else:
        guard = guard_path.read_text(encoding="utf-8")
        for required in (
            "未登记切片不得实现",
            "F11.01-A",
            "F19",
            "F21.01-A",
            "审计导出",
            "T07",
            "provider 模板能力",
            "DEC09",
        ):
            if required not in guard:
                errors.append(f"development guard missing: {required}")
    if "## 开发方向门禁" not in rules:
        errors.append("docs/AI-RULES.md missing 开发方向门禁")
    if feature_ids != tracked_feature_ids:
        errors.append("feature inventory and traceability feature IDs differ")
    if requirements != tracked_requirements:
        errors.append("feature inventory and traceability requirements differ")
    expected_tasks = [f"T{index:02d}" for index in range(1, 16)]
    if task_ids != expected_tasks:
        errors.append("TASKS.md task IDs are not exactly T01-T15")
    if missing_links:
        errors.append("relative Markdown links are missing")
    if json_errors:
        errors.append("JSON documents failed to parse")
    if missing_traceability_paths:
        errors.append("traceability references missing paths")

    return {
        "markdown_files": len(markdown_files),
        "markdown_lines": markdown_lines,
        "markdown_headings": headings,
        "json_files": len(json_files),
        "other_files": len(other_files),
        "relative_markdown_links": relative_links,
        "missing_relative_links": missing_links,
        "json_errors": json_errors,
        "feature_ids": sorted(feature_ids),
        "tracked_feature_ids": sorted(tracked_feature_ids),
        "requirements": sorted(requirements),
        "tracked_requirements": sorted(tracked_requirements),
        "task_ids": task_ids,
        "traceability_paths_checked": len(traceability_paths),
        "missing_traceability_paths": missing_traceability_paths,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    args = parser.parse_args()
    result = audit_docs(args.root.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result["errors"] else 0)


if __name__ == "__main__":
    main()
