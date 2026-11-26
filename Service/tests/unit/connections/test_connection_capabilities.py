"""T04-C T2：`send_media` 缺省按 fail-closed 补 `unverified`，且不写库。"""

from types import SimpleNamespace

import pytest

from app.modules.connections import service as conn_service
from app.modules.connections.schemas import CapabilityStatus


class _Result:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _Session:
    """最小桩：只覆盖 get_connection_capabilities 的两次读。"""

    def __init__(self, connection, provider):
        self._connection = connection
        self._provider = provider
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement):
        return _Result(self._connection)

    def get(self, model, key):
        return self._provider

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _patch_session(monkeypatch, capabilities) -> _Session:
    session = _Session(
        SimpleNamespace(provider_config_id="provider-1"),
        SimpleNamespace(capabilities=capabilities),
    )
    monkeypatch.setattr(conn_service.db, "session", lambda: session)
    return session


def test_capabilities_default_send_media_unverified(monkeypatch):
    session = _patch_session(monkeypatch, {"messaging": "supported"})

    capabilities = conn_service.get_connection_capabilities("tenant-1", "conn-1")

    assert capabilities == {
        "messaging": "supported",
        "send_media": "unverified",
        "send_template": "unverified",
    }
    # 读侧补默认，不写回数据库。
    assert (session.commits, session.rollbacks) == (0, 0)


def test_stored_capability_wins_over_default(monkeypatch):
    _patch_session(
        monkeypatch,
        {
            "messaging": "supported",
            "send_media": "supported",
            "send_template": "supported",
        },
    )

    capabilities = conn_service.get_connection_capabilities("tenant-1", "conn-1")

    assert capabilities["send_media"] == "supported"
    assert capabilities["send_template"] == "supported"


def test_send_media_never_gains_a_fourth_state(monkeypatch):
    with pytest.raises(ValueError):
        CapabilityStatus("maybe")
    # 缺键与未知键都收敛回三态：缺键补 unverified，已有值原样返回。
    _patch_session(monkeypatch, {"send_media": "unsupported"})
    assert (
        conn_service.get_connection_capabilities("tenant-1", "conn-1")["send_media"]
        == "unsupported"
    )
