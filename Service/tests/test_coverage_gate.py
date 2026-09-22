"""Line and branch coverage thresholds are enforced independently."""

import pytest

from scripts.coverage_gate import CoverageGateError, check_coverage


def test_branch_threshold_fails_even_when_line_coverage_passes():
    totals = {
        "covered_lines": 90,
        "num_statements": 100,
        "covered_branches": 15,
        "num_branches": 20,
    }

    with pytest.raises(CoverageGateError, match="branch coverage 75.00% is below 80.00%"):
        check_coverage(totals)


def test_line_threshold_fails_independently_of_branch_coverage():
    totals = {
        "covered_lines": 79,
        "num_statements": 100,
        "covered_branches": 20,
        "num_branches": 20,
    }

    with pytest.raises(CoverageGateError, match="line coverage 79.00% is below 80.00%"):
        check_coverage(totals)


def test_coverage_gate_accepts_both_thresholds():
    totals = {
        "covered_lines": 80,
        "num_statements": 100,
        "covered_branches": 17,
        "num_branches": 20,
    }

    check_coverage(totals)
