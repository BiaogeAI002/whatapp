"""Enforce independent minimum line and branch coverage from coverage.py JSON."""

from collections.abc import Mapping


class CoverageGateError(ValueError):
    """Coverage data is invalid or one of the independent gates did not pass."""


def check_coverage(
    totals: Mapping[str, int], *, threshold: float = 80.0
) -> tuple[float, float]:
    required = {
        "covered_lines",
        "num_statements",
        "covered_branches",
        "num_branches",
    }
    missing = required - totals.keys()
    if missing:
        raise CoverageGateError(f"coverage totals missing fields: {', '.join(sorted(missing))}")

    lines = totals["num_statements"]
    branches = totals["num_branches"]
    if lines <= 0 or branches <= 0:
        raise CoverageGateError("coverage totals must contain statements and branches")

    line_percent = totals["covered_lines"] * 100 / lines
    branch_percent = totals["covered_branches"] * 100 / branches
    failures = []
    if line_percent < threshold:
        failures.append(f"line coverage {line_percent:.2f}% is below {threshold:.2f}%")
    if branch_percent < threshold:
        failures.append(f"branch coverage {branch_percent:.2f}% is below {threshold:.2f}%")
    if failures:
        raise CoverageGateError("; ".join(failures))
    return line_percent, branch_percent
