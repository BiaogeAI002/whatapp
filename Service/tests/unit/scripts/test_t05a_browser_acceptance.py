"""Regression tests for the T05-A browser acceptance verdict."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "t05a_browser_acceptance.py"
)
sys.path.insert(0, str(SCRIPT_PATH.parent))
SPEC = importlib.util.spec_from_file_location("t05a_browser_acceptance", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _passing_result() -> dict[str, object]:
    return {
        "m_connection_status": 200,
        "m_connection_count": 1,
        "k_connection_status": 200,
        "k_connection_count": 1,
        "ambiguous_m_plus_k_status": 401,
        "k_management_route_status": 401,
        "k_write_route_status": 401,
        "old_key_after_rotate_status": 401,
        "new_key_after_rotate_status": 200,
        "revoked_key_status": 401,
    }


def test_acceptance_statuses_allow_the_frozen_t05a_outcome() -> None:
    MODULE._assert_acceptance_statuses(_passing_result())


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("m_connection_status", 500),
        ("m_connection_count", 0),
        ("k_connection_status", 500),
        ("k_connection_count", 2),
        ("ambiguous_m_plus_k_status", 200),
        ("k_management_route_status", 200),
        ("k_write_route_status", 422),
        ("old_key_after_rotate_status", 200),
        ("new_key_after_rotate_status", 401),
        ("revoked_key_status", 200),
    ],
)
def test_acceptance_statuses_reject_any_unexpected_outcome(
    field: str, bad_value: int
) -> None:
    result = _passing_result()
    result[field] = bad_value

    with pytest.raises(AssertionError, match=field):
        MODULE._assert_acceptance_statuses(result)
