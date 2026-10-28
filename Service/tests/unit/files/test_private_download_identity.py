"""Private download helpers fail closed when the M session lacks membership."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.errors import AUTH_REQUIRED
from app.modules.files import api as files_api
from app.modules.files.downloads import resolve_private_file_download_policy
from app.modules.files.models import FileRecord
from app.modules.identity.services.common import ServiceError


def test_ticket_and_gateway_helpers_require_member_identity(monkeypatch):
    monkeypatch.setattr(
        files_api,
        "_actor",
        lambda _request: ({}, "auth-session-without-member"),
    )
    monkeypatch.setattr(
        files_api,
        "_require_permission",
        lambda _actor, _permission: None,
    )

    for call in (
        lambda: files_api._guard(
            SimpleNamespace(),
            "files.read",
        ),
        lambda: files_api._download_private_file(
            "download-ticket",
            SimpleNamespace(),
        ),
    ):
        with pytest.raises(ServiceError) as rejected:
            call()
        assert rejected.value.code == AUTH_REQUIRED
        assert rejected.value.status_code == 401


def test_unknown_purpose_cannot_use_the_private_download_gateway():
    file_result = MagicMock()
    file_result.scalar_one_or_none.return_value = FileRecord(
        purpose="unexpected",
        status="ready",
    )
    delete_result = MagicMock()
    delete_result.first.return_value = None
    session = MagicMock()
    session.execute.side_effect = [file_result, delete_result]

    with pytest.raises(ServiceError) as rejected:
        resolve_private_file_download_policy(
            session,
            "tenant-id",
            "file-id",
        )

    assert rejected.value.code == "RESOURCE_NOT_FOUND"
    assert rejected.value.status_code == 404
