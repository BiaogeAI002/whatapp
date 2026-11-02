"""Dictionary helpers fail closed when an authenticated actor lacks membership."""

from types import SimpleNamespace

import pytest

from app.core.errors import AUTH_REQUIRED
from app.modules.dictionaries import api as dictionary_api
from app.modules.identity.services.common import ServiceError


def test_dictionary_context_requires_member_identity(monkeypatch):
    monkeypatch.setattr(
        dictionary_api,
        "_actor",
        lambda _request: ({}, "auth-session-without-member"),
    )
    monkeypatch.setattr(
        dictionary_api,
        "_require_permission",
        lambda _actor, _permission: None,
    )

    with pytest.raises(ServiceError) as rejected:
        dictionary_api._member_context(
            SimpleNamespace(),
            "dictionaries.read",
        )

    assert rejected.value.code == AUTH_REQUIRED
    assert rejected.value.status_code == 401
