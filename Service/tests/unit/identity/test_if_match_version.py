"""Shared If-Match version parsing guards for mutable resources."""

import pytest
from starlette.requests import Request

from app.core.errors import INVALID_REQUEST, PRECONDITION_REQUIRED
from app.modules.identity import api, service


def _request(if_match: str | list[str] | None) -> Request:
    values = [] if if_match is None else [if_match] if isinstance(if_match, str) else if_match
    headers = [(b"if-match", value.encode()) for value in values]
    return Request(
        {
            "type": "http",
            "method": "PATCH",
            "scheme": "http",
            "path": "/",
            "headers": headers,
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 1),
        }
    )


def test_missing_if_match_is_precondition_required():
    with pytest.raises(service.ServiceError) as caught:
        api._if_match_version(_request(None))

    assert caught.value.code == PRECONDITION_REQUIRED
    assert caught.value.status_code == 428


def test_exact_quoted_positive_version_is_parsed():
    assert api._if_match_version(_request('"1"')) == 1


def test_oversized_quoted_version_is_invalid_request():
    with pytest.raises(service.ServiceError) as caught:
        api._if_match_version(_request(f'"{"9" * 4301}"'))

    assert caught.value.code == INVALID_REQUEST
    assert caught.value.status_code == 400


@pytest.mark.parametrize("if_match", [['"1"', '"2"'], ['"1"', '"1"']])
def test_multiple_if_match_fields_are_invalid_request(if_match: list[str]):
    with pytest.raises(service.ServiceError) as caught:
        api._if_match_version(_request(if_match))

    assert caught.value.code == INVALID_REQUEST
    assert caught.value.status_code == 400


@pytest.mark.parametrize(
    "if_match",
    [
        "1",
        'W/"1"',
        '"1", "2"',
        "*",
        '""',
        '"0"',
    ],
)
def test_non_exact_or_non_positive_if_match_is_invalid_request(if_match: str):
    with pytest.raises(service.ServiceError) as caught:
        api._if_match_version(_request(if_match))

    assert caught.value.code == INVALID_REQUEST
    assert caught.value.status_code == 400
