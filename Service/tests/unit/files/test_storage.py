"""Private storage path and atomic-write boundaries."""

import os

import pytest

from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError


def test_local_storage_rejects_traversal_and_absolute_keys(tmp_path):
    storage = LocalPrivateStorage(tmp_path)

    for key in ("../escape", "tenant/../../escape", "/absolute/path"):
        with pytest.raises(StorageSecurityError):
            storage.temporary_upload_path(key)


def test_local_storage_commits_atomically_with_private_permissions(tmp_path):
    storage = LocalPrivateStorage(tmp_path)
    key = "tenants/acme/files/file-1"
    temporary = storage.temporary_upload_path(key)
    temporary.write_bytes(b"header\nvalue\n")

    assert stat_mode(temporary) == 0o600
    storage.commit_quarantine(key)

    assert not temporary.exists()
    with storage.open_quarantine(key) as stream:
        assert stream.read() == b"header\nvalue\n"
    final_path = tmp_path / key
    assert stat_mode(final_path) == 0o600


def test_local_storage_delete_removes_partial_and_final(tmp_path):
    storage = LocalPrivateStorage(tmp_path)
    key = "tenants/acme/files/file-1"
    temporary = storage.temporary_upload_path(key)
    temporary.write_bytes(b"partial")
    storage.delete(key)
    assert not temporary.exists()

    temporary.write_bytes(b"complete")
    storage.commit_quarantine(key)
    storage.delete(key)
    assert not (tmp_path / key).exists()


def test_local_storage_rejects_symlink_escape(tmp_path):
    root = tmp_path / "private"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "tenants").symlink_to(outside, target_is_directory=True)
    storage = LocalPrivateStorage(root)

    with pytest.raises(StorageSecurityError):
        storage.temporary_upload_path("tenants/acme/files/file-1")


def stat_mode(path):
    return os.stat(path).st_mode & 0o777
