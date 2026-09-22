"""Check separate line and branch coverage thresholds in a pytest-cov JSON report."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from coverage_gate import CoverageGateError, check_coverage


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--threshold", type=float, default=80.0)
    args = parser.parse_args()

    try:
        report: dict[str, Any] = json.loads(args.report.read_text(encoding="utf-8"))
        line_percent, branch_percent = check_coverage(
            report["totals"], threshold=args.threshold
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, CoverageGateError) as exc:
        print(f"coverage gate failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"coverage gate passed: line={line_percent:.2f}% "
        f"branch={branch_percent:.2f}% threshold={args.threshold:.2f}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
