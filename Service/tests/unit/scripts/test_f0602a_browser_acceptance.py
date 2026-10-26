"""Regression tests for the F06.02A browser acceptance verdict."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "f0602a_browser_acceptance.py"
)
sys.path.insert(0, str(SCRIPT_PATH.parent))
SPEC = importlib.util.spec_from_file_location("f0602a_browser_acceptance", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


@pytest.mark.parametrize("status", ["delivered", "read"])
def test_delivery_verdict_accepts_provider_delivery_states(status: str) -> None:
    MODULE._assert_delivery_verdict(
        {
            "first_response_status": 202,
            "replay_response_status": 202,
            "replay_same_message": True,
            "final_message": {"status": status},
        }
    )


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("first_response_status", 500),
        ("replay_response_status", 409),
        ("replay_same_message", False),
        ("final_message", None),
        ("final_message", {"status": "accepted"}),
        ("final_message", {"status": "failed"}),
        ("final_message", {"status": "unknown"}),
    ],
)
def test_delivery_verdict_rejects_incomplete_or_failed_runs(
    field: str, bad_value: object
) -> None:
    result = {
        "first_response_status": 202,
        "replay_response_status": 202,
        "replay_same_message": True,
        "final_message": {"status": "read"},
    }
    result[field] = bad_value

    with pytest.raises(AssertionError, match=field):
        MODULE._assert_delivery_verdict(result)
